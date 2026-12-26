#!/usr/bin/env bash
# Freestanding memory-safety gate (E3/S8):
#
#   §1 compile-only: embedded negatives rejected; hosted-only ISR/MMIO mirrors compile
#   §2 QEMU runtime: chan_xu_basic (10), irq_xu (7) on Thumb and RV32
#
# Skips QEMU lanes cleanly when qemu-system-arm / qemu-system-riscv32 are absent.
#
# Usage:
#   scripts/safety_embedded.sh
#   scripts/safety_embedded.sh --gen1=/path/to/gen1
set -euo pipefail
# Machine-readable boundary role: embedded safety oracle evidence.
BOUNDARY_LANE=product
cd "$(dirname "$0")/.."
ROOT=$(pwd -P)
export XU_ROOT="$ROOT"
cd "$ROOT"

GEN1=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --xu=*|--gen1=*) GEN1="${1#*=}" ;;
        *) echo "safety_embedded: unknown arg $1"; exit 1 ;;
    esac
    shift
done

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fail() { echo "safety_embedded: FAIL ($1)"; exit 1; }

HOST_SEED_RESOLVER="$ROOT/scripts/xu_host_seed.sh"
PRODUCT_COMPILER_RUNNER="$ROOT/scripts/run_product_compiler.sh"
GEN1=$(XU_SEED="$GEN1" "$HOST_SEED_RESOLVER")
compile_product() {
    "$PRODUCT_COMPILER_RUNNER" "$GEN1" build "$@"
}
echo "safety_embedded: lane=product compiler=$GEN1" >&2

# Compiler permissions are validated by the resolver.


pass=0
skip=0
fail_n=0
compile_n=0

# §1a — must be rejected at compile time on freestanding targets.
EMBED_NEG="volatile_mmio_outside irq_heap_call"
for n in $EMBED_NEG; do
    prog="tests/gen1/safety/embedded/${n}.xu"
    [ -f "$prog" ] || fail "missing embedded negative $prog"
    case "$n" in
        volatile_mmio_outside) message="address is outside the target MMIO window" ;;
        irq_heap_call) message="cannot call 'heap' from irq handler" ;;
    esac
    for target in thumbv7em-none riscv32imac-none; do
        if compile_product "$prog" --target "$target" -o "$tmp/${n}_${target}.elf" \
            >"$tmp/${n}_${target}.out" 2>"$tmp/${n}_${target}.err"; then
            echo "FAIL $n/$target (expected compile error)"
            fail_n=$((fail_n + 1))
        elif [ "$?" -eq 1 ] && [ ! -e "$tmp/${n}_${target}.elf" ] &&
             grep -Fq "$message" "$tmp/${n}_${target}.err"; then
            echo "PASS $n/$target (compile rejected)"
            pass=$((pass + 1))
            compile_n=$((compile_n + 1))
        else
            echo "FAIL $n/$target (expected diagnostic: $message)"
            sed 's/^/  /' "$tmp/${n}_${target}.err"
            fail_n=$((fail_n + 1))
        fi
    done
done

# §1b — hosted safety negatives must compile on Thumb (inverse profile).
EMBED_HOSTED_MIRROR="volatile_hosted raise_irq_hosted"
for n in $EMBED_HOSTED_MIRROR; do
    prog="tests/gen1/safety/${n}.xu"
    [ -f "$prog" ] || fail "missing hosted mirror $prog"
    if compile_product "$prog" --target thumbv7em-none -o "$tmp/${n}_thumb.elf" \
        >"$tmp/${n}_thumb.out" 2>"$tmp/${n}_thumb.err"; then
        echo "PASS $n/thumb (hosted-only API allowed on embedded)"
        pass=$((pass + 1))
        compile_n=$((compile_n + 1))
    else
        echo "FAIL $n/thumb (expected compile success on embedded)"
        sed 's/^/  /' "$tmp/${n}_thumb.err"
        fail_n=$((fail_n + 1))
    fi
done

# Pass only on the complete UART line and a clean guest exit. Thumb's
# SYS_EXIT_EXTENDED uses BKPT 0xAB, which needs semihosting on MPS2.
run_embedded() {
    local elf=$1 want=$2 name=$3 board=$4
    shift 4
    if python3 - "$elf" "$want" "$@" <<'PY'
import subprocess, sys
elf, want = sys.argv[1:3]
command = [*sys.argv[3:], "-nographic", "-kernel", elf]
try:
    result = subprocess.run(command, capture_output=True, timeout=8)
except subprocess.TimeoutExpired:
    sys.exit("QEMU timed out")
stdout = result.stdout.replace(b"\r\n", b"\n")
if result.returncode != 0 or result.stderr.strip() or stdout != (want + "\n").encode():
    sys.exit(f"QEMU exit {result.returncode}, stdout={stdout[:256]!r}, stderr={result.stderr[:512]!r}")
PY
    then
        echo "PASS $name ($board/$want)"
        pass=$((pass + 1))
    else
        echo "FAIL $name ($board/$want)"
        fail_n=$((fail_n + 1))
    fi
}

run_pair() {
    local target=$1 board=$2 name want elf
    shift 2
    for name in chan_xu_basic irq_xu; do
        case "$name" in
            chan_xu_basic) want=10 ;;
            irq_xu) want=7 ;;
        esac
        elf="$tmp/${name}_${board}.elf"
        if compile_product "tests/embedded/$name.xu" --target "$target" -o "$elf"; then
            run_embedded "$elf" "$want" "$name" "$board" "$@"
        else
            echo "FAIL $name ($board build)"
            fail_n=$((fail_n + 1))
        fi
    done
}

if command -v qemu-system-arm >/dev/null 2>&1; then
    run_pair thumbv7em-none thumb qemu-system-arm -M mps2-an386 -semihosting
    if qemu-system-arm -M help 2>&1 | grep -F "olimex-stm32-h405" >/dev/null; then
        if compile_product tests/embedded/stm32f4_smoke.xu --target thumbv7em-none --board stm32f4 -o "$tmp/stm32f4_smoke.elf"; then
            run_embedded "$tmp/stm32f4_smoke.elf" "STM32F4_OK" stm32f4_smoke stm32f4 qemu-system-arm -M olimex-stm32-h405 -semihosting
        else
            echo "FAIL stm32f4_smoke (stm32f4 build)"
            fail_n=$((fail_n + 1))
        fi
    else
        echo "SKIP stm32f4 (no olimex-stm32-h405 machine in qemu-system-arm)"
        skip=$((skip + 1))
    fi
else
    echo "SKIP thumb chan_xu_basic + irq_xu and stm32f4 (no qemu-system-arm)"
    skip=$((skip + 3))
fi

if command -v qemu-system-riscv32 >/dev/null 2>&1; then
    run_pair riscv32imac-none rv32 qemu-system-riscv32 -M virt -bios none
else
    echo "SKIP rv32 chan_xu_basic + irq_xu (no qemu-system-riscv32)"
    skip=$((skip + 2))
fi

echo "safety_embedded: PASS=$pass SKIP=$skip FAIL=$fail_n (compile_checks=$compile_n)"
[ "$fail_n" -eq 0 ] || fail "$fail_n embedded lane(s) failed"
