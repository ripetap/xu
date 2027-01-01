# `xu-setup` — Universal Cross-Platform Installer Packager & Runtime

`xu-setup` (also available via `xu setup`) serves two roles in a single self-contained native binary:

1. **Universal Installer Packager & Runtime (`XUPACK02`)**: Packages any application directory, CLI binary, or desktop bundle into compressed, SHA-256-verified cross-platform installers with native GUI wizard, silent CLI, dry-run, upgrade preservation, OS integration, and clean uninstall.
2. **Xu SDK Installer (legacy & default mode)**: When invoked with no embedded user-application payload (or with a `XUPACK01` SDK archive), installs or updates the Xu compiler toolchain and standard library exactly as before.

## Packager Commands

```sh
# 1. Generate a starter setup.xun manifest (pre-fills name, id, version from xu.xun if present)
xu-setup init [DIR] [--force]

# 2. Pack an application directory or manifest into a compressed installer
xu-setup pack [MANIFEST_OR_DIR] [options]

# 3. Inspect metadata, compression ratio, and verify SHA-256 + archive integrity
xu-setup inspect <INSTALLER_PATH> [--verify] [--json]
```

### Common `pack` Options

| Option | Description |
| --- | --- |
| `-o, --output PATH` | Output installer path |
| `--target TARGET` | `macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`, `linux-riscv64`, `linux-loongarch64`, `windows-x64`, `windows-arm64` (default: host) |
| `--format FMT` | `auto` (default), `app`, `pkg`, `dmg` (macOS only), `deb`, `rpm` (Linux only, pure-Xu cross-platform), `bin`, `exe` |
| `--stub PATH` | Explicit target `xu-setup` stub executable |
| `--compression ALGO` | `zstd` (default), `gzip`, `zip`, `none` |
| `--level N` | Compression level `0..9` (default: `3` for `zstd`, `6` for `gzip`/`zip`) |
| `--name`, `--id`, `--version` | Display name, reverse-DNS identifier, and version |
| `--publisher`, `--description`, `--homepage` | Metadata shown in installer wizard & OS registry |
| `--source PATH` | Source directory or single file to package |
| `--icon PATH` | PNG icon embedded in GUI wizard, macOS `AppIcon.icns`, and Linux `.desktop` |
| `--license PATH` | License file path to embed |
| `--accent HEX` | Theme accent hex color without spaces before `#` (e.g. `FB7185`) |
| `--app-bundle RELPATH` | Relative macOS `.app` bundle inside payload |
| `--bin RELPATH` | Executable relative path (repeatable) |
| `--path-dir RELPATH` | Subdirectory added to `PATH` |
| `--add-path` / `--no-add-path` | Toggle `PATH` configuration |
| `--shortcuts` / `--no-shortcuts` | Toggle OS shortcuts / `.app` installation |
| `--desktop-shortcut` | Create a Windows Desktop `.lnk` shortcut |
| `--terminal` | Set `Terminal=true` in Linux `.desktop` entries |
| `--category CAT` | Freedesktop `.desktop` category (default: `Utility`) |
| `--env KEY=VAL` | Environment variable to set (`${PREFIX}` expands to install dir; repeatable) |
| `--default-prefix DIR` | Override default install prefix for the host OS |
| `--pkg-name NAME` | Override Linux `.deb`/`.rpm` package name (alias: `--linux-package`) |
| `--install-dir DIR` | Override Linux `.deb`/`.rpm` install root (default: `/usr/lib/<pkg>`) |
| `--recommends LIST` | Linux `.deb`/`.rpm` `Recommends` list (defaults to `xu-assets` when `shared_assets.id` is `org.xulang.assets`) |
| `--maintainer TEXT` | Linux `.deb`/`.rpm` `Maintainer` / `Packager` metadata |
| `--license-name SPDX` | RPM `License` header tag (e.g. `MIT`, `Apache-2.0`) |

## Built-In Pure-Xu Compression

Payload archives are sorted deterministically by relative path for reproducible builds and verified via SHA-256 **before** decompression (bounded by a 512 MiB extraction limit):

- **`zstd`** (default, level `3`, range `0..9`): tar + pure-Xu Zstandard (`#compress/zstd`).
- **`gzip`** (level `6`, range `1..9`): tar + pure-Xu gzip (`#compress/gzip`).
- **`zip`** (level `6`, `0` = STORE): pure-Xu ZIP (`#archive/zip`, DEFLATE/STORE).
- **`none`**: uncompressed tar.

## `setup.xun` Manifest Reference

In XUN, a `#` preceded by whitespace begins a comment — write hex colors without a leading `#` (e.g. `accent: FB7185`) or quote them (`accent: "#FB7185"`).

```xun
name: MyApp
id: org.example.myapp
version: !ver 1.0.0
publisher: Example Corp
description: Fast native desktop and CLI application
homepage: https://example.com
accent: FB7185
icon: brand/icon.png
license: LICENSE
compression: zstd
compression_level: 6
source: dist/stage
# app_bundle: MyApp.app
bins:
  - bin/myapp
path_dir: bin
add_to_path: !b true
shortcuts: !b true
desktop_shortcut: !b false
terminal: !b false
app_category: Utility
env:
  MYAPP_HOME: "${PREFIX}"
prefix:
  macos: ~/.local/share/myapp
  linux: ~/.local/share/myapp
  windows_user: "%LOCALAPPDATA%\\MyApp"
  windows_system: "%ProgramFiles%\\MyApp"
```

## Cross-Platform Output Formats & OS Integration

| Platform | Formats | OS Integration |
| --- | --- | --- |
| **macOS** | `.app` (default, ad-hoc signed, `AppIcon.icns`), `.pkg` (`pkgbuild --nopayload` + `postinstall`), `.dmg` (`Setup.app` + optional drag-to-`Applications`), signed single-file Mach-O (`__XU_PKG/__package`) | Copies `app_bundle` to `~/Applications` (user) or `/Applications` (`--all-users`); manages app-scoped `# >>> xu-setup:<id> >>>` blocks in `~/.zshrc`, `~/.bashrc`, `~/.bash_profile`, `~/.profile`, and `config.fish` (or `/etc/paths.d/<slug>` for `.pkg`). |
| **Linux** | Single-file ELF (`XUPACK02`), native `.deb` (`deb(5)` / GNU `ar`), native `.rpm` (RPM v4 / gzip SVR4 `newc` CPIO) — zero external `dpkg-deb`/`rpmbuild` required, cross-platform | Installs binaries under `/usr/lib/<pkg>` with `/usr/bin/<bin>` symlinks, Freedesktop `<id>.desktop` + `hicolor/256x256/apps/<id>.png`, `/usr/share/doc/<pkg>/LICENSE`, and optional `Recommends` (or app-scoped shell RC blocks for single-file `-setup`). |
| **Windows** | Single-file GUI `.exe` (`XUPACK02`; auto-built with `pack_windows_ui_oneexe.py` when MinGW is present) | Supports UAC elevation (`--all-users`), safe `HKCU`/`HKLM` `Path` and env registry updates, Add/Remove Programs (`Uninstall\<id>`), Start Menu / Desktop `.lnk` shortcuts, generated `uninstall.cmd`, and `WM_SETTINGCHANGE` broadcast. |

### Cross-Target Stub Resolution

When packing for a non-host target, `xu-setup` resolves the target stub in order:

1. Explicit `--stub PATH`
2. `<sdk_root>/bin/platform/<target>/xu-setup[.exe]`
3. Cache at `$XDG_CACHE_HOME/xu/setup-stubs/<version>/<target>/` (or `~/.cache/xu/setup-stubs/...`, falling back to a temporary directory if unwritable)
4. On-demand build via the sibling `xu` compiler (using `pack_windows_ui_oneexe.py` / `pack_macos_ui_oneexe.py` when available, otherwise `xu build --target <target> --no-desktop`)

## `XUPACK02` Container Layout

Single-file installers append a 48-byte ASCII trailer (or embed the same payload inside macOS Mach-O segment `__XU_PKG` / section `__package`):

```text
[stub executable][compressed payload][icon.png bytes][manifest.xun bytes][48B trailer]
trailer = <16-digit payload_len><12-digit icon_len><12-digit manifest_len>XUPACK02
```

macOS `.app` installers store the same contents in `Contents/Resources/payload.bin`, `Contents/Resources/icon.png`, and `Contents/Resources/xupack.xun`.

On install, files are extracted into a private staging directory, verified by SHA-256 prior to decompression, atomically swapped into `--prefix` (preserving unmanaged user files using `.xu-installed.xun` and rolling back on error).

## Installer Runtime Options

```text
--prefix DIR, -p DIR   Install directory (default: manifest prefix or ~/.xu)
--yes, -y, --silent    Install without GUI or prompts
--no-modify-path       Skip shell RC / registry PATH and env updates
--no-shortcuts         Skip desktop/menu shortcuts and macOS .app copy
--all-users            System-wide install (Windows UAC; macOS .pkg postinstall)
--current-user         Per-user install (Windows)
--dry-run              Show installation or uninstall plan without modifying disk
--uninstall            Remove installed files, ledger integration, and shell blocks
--gui                  Force native graphical wizard
--cli                  Force terminal mode
```
