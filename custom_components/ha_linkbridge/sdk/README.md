# Bundled SDK assets

These files are third-party assets and are not covered by the source licence of
the Python code in this directory.

* `amd64/libhilink_bridge.so` — SHA-256 `0579e6f3cee0320d1533e5a96cc6d72a065a43050eff4edcb7afd6a9a52c7b58`
* `aarch64/libhilink_bridge.so` — SHA-256 `85ba2875c46bfa610e263d92952f8ec3f23b9765a70b6b106fecc157de9ec1e0`
* `config/hilink.cfg`, `config/hilink_bak.cfg` — runtime SDK configuration

Origin: <https://github.com/Wangxiaokang666-666/ha_hwhomebridge> (Apache-2.0).
The binaries are redistributed unmodified. See the repository-level
`THIRD_PARTY_NOTICES.md` and `NOTICE` files.

The SDK exposes the Huawei HiLink gateway profile and cloud connectivity. It is
loaded only on Linux amd64/aarch64 and is never executed on unsupported hosts.
