"""ctypes binding for the bundled Huawei HiLink bridge SDK.

The SDK is a Linux shared library. The bridge only calls a small, stable part
of its API; the ctypes signatures below are intentionally explicit so a
mismatch fails loudly instead of corrupting memory.

The library and its two configuration files are third-party assets. See
``THIRD_PARTY_NOTICES.md`` in the repository root for provenance and licence
details.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import platform
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

CALLBACK_ACTION = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_char_p)
CALLBACK_TYPE_CHECK = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p)
CALLBACK_DEV_STATUS = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p)
CALLBACK_BRIDGE_STATUS = ctypes.CFUNCTYPE(None, ctypes.c_int)
CALLBACK_CHAR_STATE = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p)
CALLBACK_PIN = ctypes.CFUNCTYPE(ctypes.c_int)
CALLBACK_ROOM_INFO = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
)


class SdkError(RuntimeError):
    """Base error for the Huawei SDK wrapper."""


class SdkUnavailable(SdkError):
    """Raised when the SDK cannot run on this platform."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(slots=True)
class SdkCallbacks:
    """Callbacks invoked from SDK-owned threads.

    Implementations must return quickly. Blocking work belongs on a worker
    thread, never in these functions.
    """

    action: Callable[[str, str], None]
    type_index: Callable[[str], int]
    dev_status: Callable[[str, str], int]
    bridge_status: Callable[[int], None]
    char_state: Callable[[str, str], str | None]
    pin: Callable[[], int]
    room_info: Callable[[str], tuple[str, str]]


def _decode(value: bytes | None) -> str:
    if not value:
        return ""
    return value.decode("utf-8", errors="replace")


class HilinkSdk:
    """Load and drive the bundled HiLink bridge SDK."""

    def __init__(self, config_dir: str, native: Any) -> None:
        self._config_dir = Path(config_dir)
        self._native = native
        self._lib: ctypes.CDLL | None = None
        self._callbacks: SdkCallbacks | None = None
        self._started = False
        self._arch = ""
        self._so_path: Path | None = None
        self._ac_buffer: Any = None
        self._char_cache: dict[tuple[str, str], bytes] = {}

        # Keep the CFUNCTYPE objects alive for as long as the native library
        # holds their function pointers.
        self._action_cb: Any = None
        self._type_cb: Any = None
        self._dev_status_cb: Any = None
        self._bridge_status_cb: Any = None
        self._char_state_cb: Any = None
        self._pin_cb: Any = None
        self._room_cb: Any = None

    # ------------------------------------------------------------------
    # Platform / loading
    # ------------------------------------------------------------------

    @staticmethod
    def resolve_platform(
        machine: str | None = None,
        system: str | None = None,
        sdk_root: Path | None = None,
    ) -> tuple[str, Path]:
        """Resolve the shared-library path for the current platform."""
        system = system or sys.platform
        if not system.startswith("linux"):
            raise SdkUnavailable(
                "unsupported_os",
                "Huawei HiLink SDK is only available on Linux (amd64/aarch64)",
            )

        machine = (machine or platform.machine() or "").lower()
        if machine in ("x86_64", "amd64"):
            arch = "amd64"
        elif machine in ("aarch64", "arm64"):
            arch = "aarch64"
        else:
            raise SdkUnavailable(
                "unsupported_arch",
                f"Unsupported CPU architecture for HiLink SDK: {machine or 'unknown'}",
            )

        root = sdk_root or Path(__file__).resolve().parent / "sdk"
        so_path = root / arch / "libhilink_bridge.so"
        if not so_path.is_file():
            raise SdkUnavailable(
                "sdk_missing",
                f"Bundled HiLink SDK not found: {so_path}",
            )
        return arch, so_path

    @classmethod
    def preflight(cls) -> tuple[bool, str]:
        """Return (available, reason) without loading the library."""
        try:
            cls.resolve_platform()
        except SdkUnavailable as err:
            return False, err.reason
        return True, ""

    @property
    def arch(self) -> str:
        """Return the loaded SDK architecture."""
        return self._arch

    @property
    def loaded(self) -> bool:
        """Return True once the shared library is loaded."""
        return self._lib is not None

    @property
    def started(self) -> bool:
        """Return True once the SDK main loop has been started."""
        return self._started

    def load(self) -> None:
        """Copy configuration, load the library and configure signatures."""
        if self._lib is not None:
            return

        self._arch, self._so_path = self.resolve_platform()
        self._config_dir.mkdir(parents=True, exist_ok=True)

        source_config = Path(__file__).resolve().parent / "sdk" / "config"
        for name in ("hilink.cfg", "hilink_bak.cfg"):
            source = source_config / name
            if source.is_file():
                shutil.copyfile(source, self._config_dir / name)

        # The SDK reads this variable when its main loop starts.
        os.environ["HILINK_CONFIG_DIR"] = f"{self._config_dir}{os.sep}"

        _LOGGER.info("Loading HiLink SDK (%s): %s", self._arch, self._so_path)
        try:
            self._lib = ctypes.CDLL(str(self._so_path))
            self._configure_signatures()
            self._install_auto_ac()
        except (OSError, AttributeError) as err:
            self._lib = None
            raise SdkError(f"Unable to load HiLink SDK: {err}") from err

    def _configure_signatures(self) -> None:
        lib = self._require_lib()

        lib.GetGatewaySN.argtypes = []
        lib.GetGatewaySN.restype = ctypes.c_char_p

        lib.main.argtypes = []
        lib.main.restype = ctypes.c_int

        lib.exit_brg.argtypes = []
        lib.exit_brg.restype = ctypes.c_int

        lib.HILINK_GetDevStatus.argtypes = []
        lib.HILINK_GetDevStatus.restype = ctypes.c_int

        lib.HILINK_SetAutoAc.argtypes = [ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int]
        lib.HILINK_SetAutoAc.restype = None

        lib.HilinkSyncBrgDevStatus.argtypes = [ctypes.c_char_p, ctypes.c_int]
        lib.HilinkSyncBrgDevStatus.restype = ctypes.c_int

        lib.UpdateHAStatus.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.UpdateHAStatus.restype = ctypes.c_int

        lib.RegHomeAssistantPyCB.argtypes = [
            CALLBACK_ACTION,
            CALLBACK_TYPE_CHECK,
            CALLBACK_DEV_STATUS,
            CALLBACK_BRIDGE_STATUS,
            CALLBACK_CHAR_STATE,
        ]
        lib.RegHomeAssistantPyCB.restype = None

        if hasattr(lib, "RegPINQueryCallback"):
            lib.RegPINQueryCallback.argtypes = [CALLBACK_PIN]
            lib.RegPINQueryCallback.restype = None

        if hasattr(lib, "RegGetRoomInfoCallback"):
            lib.RegGetRoomInfoCallback.argtypes = [CALLBACK_ROOM_INFO]
            lib.RegGetRoomInfoCallback.restype = None

        if hasattr(lib, "HILINK_SetPreferredIface"):
            lib.HILINK_SetPreferredIface.argtypes = [ctypes.c_char_p]
            lib.HILINK_SetPreferredIface.restype = ctypes.c_int

    def _install_auto_ac(self) -> None:
        """Install the persistent 48-byte SDK account credential."""
        ac_path = self._config_dir / "device_ac"
        ac = b""
        if ac_path.is_file():
            try:
                ac = ac_path.read_bytes()
            except OSError:
                _LOGGER.exception("Unable to read %s", ac_path)
        if len(ac) != 48:
            ac = os.urandom(48)
            try:
                ac_path.write_bytes(ac)
            except OSError:
                _LOGGER.exception("Unable to persist %s", ac_path)

        # Keep a reference: the SDK may retain the pointer for a short time.
        self._ac_buffer = (ctypes.c_ubyte * 48).from_buffer_copy(ac)
        self._require_lib().HILINK_SetAutoAc(self._ac_buffer, 48)

    def set_preferred_iface(self, iface: str | None) -> None:
        """Optionally bind the SDK to a specific network interface."""
        if not iface or self._lib is None or not hasattr(self._lib, "HILINK_SetPreferredIface"):
            return
        result = self._lib.HILINK_SetPreferredIface(iface.encode("utf-8"))
        _LOGGER.info("HILINK_SetPreferredIface(%s) = %s", iface, result)

    def start(self) -> None:
        """Start the SDK main loop. Must run in a worker thread."""
        lib = self._require_lib()
        if self._started:
            return
        result = lib.main()
        self._started = True
        _LOGGER.info("HiLink SDK main() returned %s", result)

    def gateway_sn(self) -> str:
        """Return the gateway serial number assigned by the SDK."""
        if self._lib is None:
            return ""
        return _decode(self._lib.GetGatewaySN())

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------

    def register_callbacks(self, callbacks: SdkCallbacks) -> None:
        """Register Python callbacks with the native SDK."""
        lib = self._require_lib()
        self._callbacks = callbacks

        self._action_cb = CALLBACK_ACTION(self._on_action)
        self._type_cb = CALLBACK_TYPE_CHECK(self._on_type_check)
        self._dev_status_cb = CALLBACK_DEV_STATUS(self._on_dev_status)
        self._bridge_status_cb = CALLBACK_BRIDGE_STATUS(self._on_bridge_status)
        self._char_state_cb = CALLBACK_CHAR_STATE(self._on_char_state)

        lib.RegHomeAssistantPyCB(
            self._action_cb,
            self._type_cb,
            self._dev_status_cb,
            self._bridge_status_cb,
            self._char_state_cb,
        )
        _LOGGER.debug("Registered main HiLink callbacks")

        if hasattr(lib, "RegPINQueryCallback"):
            self._pin_cb = CALLBACK_PIN(self._on_pin)
            lib.RegPINQueryCallback(self._pin_cb)
            _LOGGER.debug("Registered PIN callback")

        if hasattr(lib, "RegGetRoomInfoCallback"):
            self._room_cb = CALLBACK_ROOM_INFO(self._on_room_info)
            lib.RegGetRoomInfoCallback(self._room_cb)
            _LOGGER.debug("Registered room info callback")

    def unregister_callbacks(self) -> None:
        """Clear callback pointers before the Python bridge is unloaded."""
        if self._lib is None:
            return
        try:
            self._lib.RegHomeAssistantPyCB(
                ctypes.cast(None, CALLBACK_ACTION),
                ctypes.cast(None, CALLBACK_TYPE_CHECK),
                ctypes.cast(None, CALLBACK_DEV_STATUS),
                ctypes.cast(None, CALLBACK_BRIDGE_STATUS),
                ctypes.cast(None, CALLBACK_CHAR_STATE),
            )
            if hasattr(self._lib, "RegPINQueryCallback"):
                self._lib.RegPINQueryCallback(ctypes.cast(None, CALLBACK_PIN))
            if hasattr(self._lib, "RegGetRoomInfoCallback"):
                self._lib.RegGetRoomInfoCallback(ctypes.cast(None, CALLBACK_ROOM_INFO))
        except Exception:  # pragma: no cover - defensive against SDK versions
            _LOGGER.exception("Failed to clear HiLink callbacks")
        finally:
            self._callbacks = None
            self._char_cache.clear()

    def _on_action(self, sn_ptr: bytes | None, payload_ptr: bytes | None) -> None:
        try:
            callbacks = self._callbacks
            if callbacks is not None:
                callbacks.action(_decode(sn_ptr), _decode(payload_ptr))
        except Exception:  # pragma: no cover - must not cross the C boundary
            _LOGGER.exception("Error in HiLink action callback")

    def _on_type_check(self, sn_ptr: bytes | None) -> int:
        try:
            callbacks = self._callbacks
            if callbacks is None:
                return -1
            return int(callbacks.type_index(_decode(sn_ptr)))
        except Exception:  # pragma: no cover
            _LOGGER.exception("Error in HiLink type-check callback")
            return -1

    def _on_dev_status(self, sn_ptr: bytes | None, svc_ptr: bytes | None) -> int:
        try:
            callbacks = self._callbacks
            if callbacks is None:
                return 0
            return int(callbacks.dev_status(_decode(sn_ptr), _decode(svc_ptr)))
        except Exception:  # pragma: no cover
            _LOGGER.exception("Error in HiLink device-status callback")
            return 0

    def _on_bridge_status(self, status: int) -> None:
        try:
            callbacks = self._callbacks
            if callbacks is not None:
                callbacks.bridge_status(int(status))
        except Exception:  # pragma: no cover
            _LOGGER.exception("Error in HiLink bridge-status callback")

    def _on_char_state(
        self, sn_ptr: bytes | None, svc_ptr: bytes | None
    ) -> bytes | None:
        sn = _decode(sn_ptr)
        svc = _decode(svc_ptr)
        try:
            callbacks = self._callbacks
            if callbacks is None:
                return None
            result = callbacks.char_state(sn, svc)
            if result is None:
                return None
            encoded = result.encode("utf-8")
            # The C side copies the string immediately; the cache is an extra
            # guard against a zero-copy implementation.
            self._char_cache[(sn, svc)] = encoded
            return encoded
        except Exception:  # pragma: no cover
            _LOGGER.exception("Error in HiLink characteristic callback")
            return None

    def _on_pin(self) -> int:
        try:
            callbacks = self._callbacks
            if callbacks is None:
                return 0
            return int(callbacks.pin())
        except Exception:  # pragma: no cover
            _LOGGER.exception("Error in HiLink PIN callback")
            return 0

    def _on_room_info(
        self, sn_ptr: int | None, room_ptr: int | None, name_ptr: int | None
    ) -> None:
        try:
            callbacks = self._callbacks
            if callbacks is None or not sn_ptr:
                return
            sn = ctypes.string_at(sn_ptr).decode("utf-8", errors="replace")
            room_name, device_name = callbacks.room_info(sn)
            _write_c_string(room_ptr, room_name, 40)
            _write_c_string(name_ptr, device_name, 64)
        except Exception:  # pragma: no cover
            _LOGGER.exception("Error in HiLink room-info callback")

    # ------------------------------------------------------------------
    # Device operations
    # ------------------------------------------------------------------

    def sync_device(self, sn: str, status: int) -> None:
        """Queue a device online/offline/add/delete notification."""
        self._require_lib()
        self._native.submit(self._sync_device_job, sn, status)

    def _sync_device_job(self, sn: str, status: int) -> None:
        lib = self._require_lib()
        result = lib.HilinkSyncBrgDevStatus(sn.encode("utf-8"), status)
        if result != 0:
            _LOGGER.warning(
                "HilinkSyncBrgDevStatus(%s, %s) returned %s", sn, status, result
            )

    def update_status(self, sn: str, service: str, payload: dict[str, Any]) -> None:
        """Queue a characteristic state report."""
        self._native.submit(self._update_status_job, sn, service, payload)

    def _update_status_job(self, sn: str, service: str, payload: dict[str, Any]) -> None:
        lib = self._require_lib()
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        result = lib.UpdateHAStatus(
            sn.encode("utf-8"),
            service.encode("utf-8"),
            body.encode("utf-8"),
        )
        if result != 0:
            _LOGGER.debug(
                "UpdateHAStatus(%s, %s, %s) returned %s", sn, service, body, result
            )

    def get_dev_status(self) -> int:
        """Read the SDK device status. May block; call from a worker thread."""
        if self._lib is None:
            return 0
        return int(self._lib.HILINK_GetDevStatus())

    def stop(self) -> None:
        """Stop the SDK and release its resources."""
        if self._lib is None:
            return
        if self._started:
            try:
                result = self._lib.exit_brg()
                _LOGGER.info("HiLink SDK exit_brg() returned %s", result)
            except Exception:  # pragma: no cover
                _LOGGER.exception("Failed to stop HiLink SDK")
        self._started = False
        self._callbacks = None

    @property
    def config_dir(self) -> Path:
        """Return the SDK runtime configuration directory."""
        return self._config_dir

    def _require_lib(self) -> ctypes.CDLL:
        if self._lib is None:
            raise SdkError("HiLink SDK is not loaded")
        return self._lib


def _write_c_string(pointer: int | None, value: str, max_bytes: int) -> None:
    """Copy a UTF-8 string into a fixed-size C buffer, always NUL terminated."""
    if not pointer:
        return
    encoded = value.encode("utf-8")
    if len(encoded) > max_bytes - 1:
        # Do not split a multi-byte UTF-8 sequence at the buffer boundary.
        encoded = encoded[: max_bytes - 1].decode("utf-8", errors="ignore").encode("utf-8")
    ctypes.memmove(pointer, encoded + b"\0", len(encoded) + 1)
