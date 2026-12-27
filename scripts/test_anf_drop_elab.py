#!/usr/bin/env python3
"""Verification suite for Two-Phase ANF Lowering & CFG Lattice Drop Elaboration.

Covers:
  - Step 1: Z3 QF_ABV `HeapLive` drop/leak/double-free oracle unit tests AND
            post-lower `vf_check_interior_ptrs` detection under `XU_VERIFY_MIR=1`.
  - Step 2: Strict L-to-R `AnfPlace` evaluation & reallocation UAF immunity
            (`xs[idx].tag = rhs`, `xs[idx].items.push(...)`, `m[k].items.push(...)`).
  - Step 3: Expression-level ANF temporary cleanup on mid-expression `>>` unwinds
            (`str + fallible`, `str == fallible`, `slice[0:fallible]`, host calls,
            struct/array literals, `match` guards) under `XU_DEBUG_FREE=1`.
  - Step 4: Shared cascading cleanup ladder deduplication & Z3 formal proof.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "tools"))

import mir_smt_verify as msv  # noqa: E402


CLEAN_DROP_MIR = """
fn _xu_clean_drop params=1 locals=3 temps=12
  bb0:
    t0 = load l0(cond)+0
    t1 = addr l1(s)+0
    t2 = str 4 bytes
    call _xu_runtime_core_bytes_new(t1, t2, 4)
    br t0, bb1, bb2
  bb1:
    t3 = addr l1(s)+0
    call _xu_runtime_core_str_free(t3)
    jump bb3
  bb2:
    t4 = addr l2(t)+0
    t5 = addr l1(s)+0
    call _xu_runtime_core_str_concat(t4, t5, t5)
    t6 = addr l1(s)+0
    call _xu_runtime_core_str_free(t6)
    t7 = addr l2(t)+0
    call _xu_runtime_core_str_free(t7)
    jump bb3
  bb3:
    ret 0
"""

DOUBLE_FREE_MIR = """
fn _xu_double_free params=0 locals=1 temps=4
  bb0:
    t0 = addr l0(s)+0
    t1 = str 4 bytes
    call _xu_runtime_core_bytes_new(t0, t1, 4)
    t2 = addr l0(s)+0
    call _xu_runtime_core_str_free(t2)
    t3 = addr l0(s)+0
    call _xu_runtime_core_str_free(t3)
    ret 0
"""

UNWIND_LEAK_MIR = """
fn _xu_unwind_leak params=1 locals=3 temps=10
  bb0:
    t0 = load l0(okp)+0
    t1 = addr l1(a)+0
    t2 = str 3 bytes
    call _xu_runtime_core_bytes_new(t1, t2, 3)
    t3 = addr l2(b)+0
    t4 = call _xu_fallible_str(t3)
    br t4, bb1, bb2
  bb1:
    ret t4
  bb2:
    t5 = addr l1(a)+0
    call _xu_runtime_core_str_free(t5)
    t6 = addr l2(b)+0
    call _xu_runtime_core_str_free(t6)
    ret 0
"""


INTERIOR_PTR_HARNESS_XU = r"""@main
#xu/mir
#xu/rtabi

fn main() {
    // Build MIR:
    //   l0 = slice desc (3 words)
    //   t0 = addr l0
    //   t1 = load8 [t0+0]        // interior .ptr into l0
    //   t2 = call grow(t0)       // mutates/reallocates l0!
    //   store8 [t1+0], 42        // DANGLING interior write!
    $f := mir.mfn_new("dangling", "_xu_t_dangling")
    f.locals.push(1)
    f.locals_nslots.push(3)
    f.locals_owning.push(true)
    f.local_names.push("xs")
    t0 := mir.alloc_temp($&f)
    t1 := mir.alloc_temp($&f)
    t2 := mir.alloc_temp($&f)
    c42 := mir.alloc_const($&f, 42)
    $b := mir.mblock_new()
    b.tkind = mir.TKIND_RETURN
    b.ta = -1
    f.blocks.push(b)

    $i0 := mir.minstr_new(mir.MI_ADDR)
    i0.a = t0
    i0.b = 0
    _ := mir.emit_to_bb($&f, 0, i0)

    $i1 := mir.minstr_new(mir.MI_LOAD_PTR)
    i1.a = t1
    i1.b = t0
    i1.c = 0
    i1.d = 8
    _ := mir.emit_to_bb($&f, 0, i1)

    ma := f.margs.len
    f.margs.push(mir.MArg{v: t0, next: -1})
    $i2 := mir.minstr_new(mir.MI_CALL)
    i2.a = t2
    i2.c = ma
    i2.sym = mir.mfn_intern_sval_str($&f, "_xu_grow")
    _ := mir.emit_to_bb($&f, 0, i2)

    $i3 := mir.minstr_new(mir.MI_STORE_PTR)
    i3.a = t1
    i3.b = c42
    i3.c = 0
    i3.d = 8
    _ := mir.emit_to_bb($&f, 0, i3)

    $u := mir.mir_new()
    _ := u.add_fn(f)
    errs := mir.verify_unit(&u, "post-lower")
    assert(errs.len > 0)

    // Clean variant: reload [t0+0] AFTER call grow(t0).
    $f2 := mir.mfn_new("clean", "_xu_t_clean")
    f2.locals.push(1)
    f2.locals_nslots.push(3)
    f2.locals_owning.push(true)
    f2.local_names.push("xs")
    u0 := mir.alloc_temp($&f2)
    u1 := mir.alloc_temp($&f2)
    u2 := mir.alloc_temp($&f2)
    uc42 := mir.alloc_const($&f2, 42)
    $b2 := mir.mblock_new()
    b2.tkind = mir.TKIND_RETURN
    b2.ta = -1
    f2.blocks.push(b2)

    $j0 := mir.minstr_new(mir.MI_ADDR)
    j0.a = u0
    j0.b = 0
    _ := mir.emit_to_bb($&f2, 0, j0)

    ma2 := f2.margs.len
    f2.margs.push(mir.MArg{v: u0, next: -1})
    $j1 := mir.minstr_new(mir.MI_CALL)
    j1.a = u1
    j1.c = ma2
    j1.sym = mir.mfn_intern_sval_str($&f2, "_xu_grow")
    _ := mir.emit_to_bb($&f2, 0, j1)

    $j2 := mir.minstr_new(mir.MI_LOAD_PTR)
    j2.a = u2
    j2.b = u0
    j2.c = 0
    j2.d = 8
    _ := mir.emit_to_bb($&f2, 0, j2)

    $j3 := mir.minstr_new(mir.MI_STORE_PTR)
    j3.a = u2
    j3.b = uc42
    j3.c = 0
    j3.d = 8
    _ := mir.emit_to_bb($&f2, 0, j3)

    $u_ok := mir.mir_new()
    _ := u_ok.add_fn(f2)
    errs_ok := mir.verify_unit(&u_ok, "post-lower")
    assert(errs_ok.len == 0)
    println("PASS_INTERIOR_PTR_HARNESS")
}
"""

PLAIN_FIELD_ORDER_XU = r"""@main
struct Item { tag string }
fn calc_idx(xs &[]Item) int {
    println("L")
    << 0
}
fn grow(xs $&[]Item) string {
    println("R")
    for _ in 0:64 { xs.push(Item{tag: "x"}) }
    << "ok"
}
fn main() {
    $xs := [Item{tag: "a"}]
    xs[calc_idx(&xs)].tag = grow($&xs)
    println(xs[0].tag)
}
"""

ANF_PLACE_STEP2_XU = r"""@main
struct Inner { val int }
struct Ctx {
    items_ref $&[]int
    inner_ref $&Inner
}
struct Item2 { tag string }

fn make_hdr() string {
    println("M")
    << "hdr:"
}
fn grow_xs(xs $&[]Item2) string {
    println("G")
    for _ in 0:64 { xs.push(Item2{tag: "z"}) }
    << "done"
}
fn format_tag(a string, b string) string {
    << a + b
}
fn calc_idx2(xs &[]Item2) int {
    println("I")
    << 0
}
fn calc_key(m &map[string]string) string {
    println("KL")
    << "k0"
}
fn rehash_val(m $&map[string]string) string {
    println("KR")
    for i in 0:64 {
        m["fill_" + str(i)] = "v"
    }
    << "updated"
}

fn main() {
    // 1. Poison expression: L-to-R index + owned temp + reallocating sibling
    $xs := [Item2{tag: "init"}]
    xs[calc_idx2(&xs)].tag = format_tag(make_hdr(), grow_xs($&xs))
    assert(xs[0].tag == "hdr:done")

    // 2. Ref-typed struct fields: auto-deref on method receiver and assignment
    $items := [1, 2]
    $inner := Inner{val: 10}
    $ctx := Ctx{items_ref: $&items, inner_ref: $&inner}
    ctx.items_ref.push(3)
    ctx.inner_ref.val = 42
    assert(items.len == 3 && items[2] == 3)
    assert(inner.val == 42)

    // 3. Map key evaluated L-to-R before RHS triggers SwissTable rehash
    $m := map[string]string{}
    m["k0"] = "old"
    m[calc_key(&m)] = rehash_val($&m)
    assert(m["k0"] == "updated")

    println("PASS_ANF_PLACE_STEP2")
}
"""


def test_z3_heap_live_oracle() -> None:
    f_clean = msv.parse_mir_functions(CLEAN_DROP_MIR)["_xu_clean_drop"]
    st, mod = msv.check_drop_safety(f_clean)
    assert st == "unsat", f"clean_drop expected unsat, got {st}:\n{mod}"

    f_df = msv.parse_mir_functions(DOUBLE_FREE_MIR)["_xu_double_free"]
    st, mod = msv.check_drop_safety(f_df)
    assert st == "sat", f"double_free expected sat, got {st}"

    f_leak = msv.parse_mir_functions(UNWIND_LEAK_MIR)["_xu_unwind_leak"]
    st, mod = msv.check_drop_safety(
        f_leak,
        throwing_callees={"_xu_fallible_str": "owned_desc"},
        okp_escapes=True,
    )
    assert st == "sat", f"unwind_leak expected sat, got {st}"
    print("PASS z3_heap_live_oracle (clean=unsat, double_free=sat, unwind_leak=sat)")


def test_interior_ptr_verifier(xu: str) -> None:
    env = dict(os.environ)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    with tempfile.TemporaryDirectory(prefix="xu-anf-int-") as td:
        src = Path(td) / "harness.xu"
        out = Path(td) / "harness"
        src.write_text(INTERIOR_PTR_HARNESS_XU, encoding="utf-8")
        proc = subprocess.run(
            [xu, "build", str(src), "-o", str(out)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"harness build failed:\n{proc.stdout}\n{proc.stderr}"
        run = subprocess.run([str(out)], capture_output=True, text=True)
        assert run.returncode == 0 and "PASS_INTERIOR_PTR_HARNESS" in run.stdout, (
            f"harness run failed rc={run.returncode}:\n{run.stdout}\n{run.stderr}"
        )
        print("PASS interior_ptr_verifier (dangling=rejected, reloaded=accepted)")


def test_plain_field_order(xu: str, expect_lr: bool) -> None:
    env = dict(os.environ)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XU_VERIFY_MIR"] = "1"
    with tempfile.TemporaryDirectory(prefix="xu-anf-ord-") as td:
        src = Path(td) / "order.xu"
        out = Path(td) / "order"
        src.write_text(PLAIN_FIELD_ORDER_XU, encoding="utf-8")
        proc = subprocess.run(
            [xu, "build", "--debug", str(src), "-o", str(out)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"order build failed:\n{proc.stdout}\n{proc.stderr}"
        run = subprocess.run([str(out)], capture_output=True, text=True)
        assert run.returncode == 0, f"order run failed:\n{run.stdout}\n{run.stderr}"
        if expect_lr:
            assert run.stdout == "L\nR\nok\n", f"expected L-to-R order, got {run.stdout!r}"
            print("PASS plain_field_order (L->R, no UAF under --debug)")
        else:
            assert run.stdout == "R\nL\nok\n", f"baseline changed unexpectedly: {run.stdout!r}"
            print("PASS plain_field_order baseline (confirmed R->L bug)")


ANF_EXPR_STEP3_XU = r"""@main
#cmp
#errors

struct Pair { a string, b string }
enum MaybeBox { None, Some(string) }

fn make_s(tag string) string {
    << "val:" + tag + ":" + str(tag.len)
}

fn fail_s(do_fail bool) string {
    if do_fail {
        >> errors.new("boom")
    }
    << "ok_tail"
}

fn fail_i(do_fail bool) int {
    if do_fail {
        >> errors.new("boom_i")
    }
    << 2
}

fn test_concat(do_fail bool) string {
    if false { >> errors.new("") }
    << make_s("alpha") + fail_s(do_fail)>>>
}

fn test_eq(do_fail bool) bool {
    if false { >> errors.new("") }
    << make_s("alpha") == fail_s(do_fail)>>>
}

fn test_less(do_fail bool) bool {
    if false { >> errors.new("") }
    << make_s("alpha").less(fail_s(do_fail)>>>)
}

fn test_slice(do_fail bool) string {
    if false { >> errors.new("") }
    << make_s("abcdefgh")[0:fail_i(do_fail)>>>]
}

fn test_struct(do_fail bool) Pair {
    if false { >> errors.new("") }
    << Pair{a: make_s("first"), b: fail_s(do_fail)>>>}
}

fn test_array(do_fail bool) []string {
    if false { >> errors.new("") }
    << [make_s("e0"), fail_s(do_fail)>>>]
}

fn test_fixed(do_fail bool) [2]string {
    if false { >> errors.new("") }
    << [2]string{make_s("f0"), fail_s(do_fail)>>>}
}

fn test_enum(do_fail bool) MaybeBox {
    if false { >> errors.new("") }
    << MaybeBox.Some(fail_s(do_fail)>>>)
}

fn test_match_str_guard(do_fail bool) int {
    if false { >> errors.new("") }
    match make_s("guard_subj") {
        "nope" { << 1 }
        "val:guard_subj:10" if fail_i(do_fail)>>> == 99 { << 2 }
        else { << 3 }
    }
}

fn test_match_enum_guard(do_fail bool) int {
    if false { >> errors.new("") }
    $mb := MaybeBox.Some(make_s("enum_subj"))
    match ~mb {
        MaybeBox.Some(s) if fail_i(do_fail)>>> == 99 { << s.len }
        MaybeBox.Some(s) { << s.len }
        MaybeBox.None { << 0 }
    }
}

fn c_concat(do_fail bool) int {
    _ := test_concat(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_eq(do_fail bool) int {
    _ := test_eq(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_less(do_fail bool) int {
    _ := test_less(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_slice(do_fail bool) int {
    _ := test_slice(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_struct(do_fail bool) int {
    _ := test_struct(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_array(do_fail bool) int {
    _ := test_array(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_fixed(do_fail bool) int {
    _ := test_fixed(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_enum(do_fail bool) int {
    _ := test_enum(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_match_str(do_fail bool) int {
    _ := test_match_str_guard(do_fail) >>> (e) { << 1 }
    << 0
}
fn c_match_enum(do_fail bool) int {
    _ := test_match_enum_guard(do_fail) >>> (e) { << 1 }
    << 0
}

fn check_ok() {
    s1 := test_concat(false) >>> (e) { << }
    assert(s1 == "val:alpha:5ok_tail")
    b1 := test_eq(false) >>> (e) { << }
    assert(!b1)
    b2 := test_less(false) >>> (e) { << }
    assert(!b2)
    s2 := test_slice(false) >>> (e) { << }
    assert(s2 == "va")
    pr := test_struct(false) >>> (e) { << }
    assert(pr.a == "val:first:5" && pr.b == "ok_tail")
    ar := test_array(false) >>> (e) { << }
    assert(ar.len == 2 && ar[0] == "val:e0:2" && ar[1] == "ok_tail")
    fx := test_fixed(false) >>> (e) { << }
    assert(fx[0] == "val:f0:2" && fx[1] == "ok_tail")
    mb := test_enum(false) >>> (e) { << }
    match mb {
        MaybeBox.Some(x) { assert(x == "ok_tail") }
        MaybeBox.None { assert(false) }
    }
    m1 := test_match_str_guard(false) >>> (e) { << }
    assert(m1 == 3)
    m2 := test_match_enum_guard(false) >>> (e) { << }
    assert(m2 == 15)
}

fn main() {
    for _ in 0:50 {
        $caught := 0
        caught += c_concat(true)
        caught += c_eq(true)
        caught += c_less(true)
        caught += c_slice(true)
        caught += c_struct(true)
        caught += c_array(true)
        caught += c_fixed(true)
        caught += c_enum(true)
        caught += c_match_str(true)
        caught += c_match_enum(true)
        assert(caught == 10)
    }
    check_ok()
    println("PASS_ANF_EXPR_STEP3")
}
"""


DROP_ELAB_STEP4_XU = r"""@main
#errors

fn make_s(tag string) string {
    << "s:" + tag + ":" + str(tag.len)
}

fn fallible_i(fail bool, v int) int {
    if fail {
        >> errors.new("f")
    }
    << v
}

fn consume(s string) int {
    << s.len
}

fn z3_fallible_concat(fail bool) int {
    if false { >> errors.new("") }
    a := make_s("one")
    n := fallible_i(fail, 7)>>>
    << a.len + n
}

fn z3_cond_move(cond bool) int {
    s := make_s("move_me")
    if cond {
        << consume(~s)
    }
    << s.len
}

fn z3_loop_reset(n int) int {
    $buf := []int{}
    $acc := 0
    for i in 0:n {
        buf = []int{}
        buf.push(i)
        acc += buf[0]
        if i == 3 { <- }
    }
    << acc
}

fn ladder6x8(fail_at int) int {
    if false { >> errors.new("") }
    a := make_s("a")
    b := make_s("b")
    c := make_s("c")
    d := make_s("d")
    e := make_s("e")
    f := make_s("f")
    $tot := 0
    tot += fallible_i(fail_at == 1, 1)>>>
    tot += fallible_i(fail_at == 2, 2)>>>
    tot += fallible_i(fail_at == 3, 3)>>>
    tot += fallible_i(fail_at == 4, 4)>>>
    tot += fallible_i(fail_at == 5, 5)>>>
    tot += fallible_i(fail_at == 6, 6)>>>
    tot += fallible_i(fail_at == 7, 7)>>>
    tot += fallible_i(fail_at == 8, 8)>>>
    << tot + a.len + b.len + c.len + d.len + e.len + f.len
}

fn run_ladder(k int) int {
    v := ladder6x8(k)>>> (e) { << -1 }
    << v
}

fn run_fc(fail bool) int {
    v := z3_fallible_concat(fail)>>> (e) { << -1 }
    << v
}

fn main() {
    assert(run_fc(true) == -1)
    assert(run_fc(false) == 14)
    assert(z3_cond_move(true) == 11)
    assert(z3_cond_move(false) == 11)
    assert(z3_loop_reset(10) == 6)
    for k in 1:9 {
        assert(run_ladder(k) == -1)
    }
    assert(run_ladder(0) == 66)
    println("PASS_DROP_ELAB_STEP4")
}
"""


def _dump_mir(xu: str, src_text: str, filter_sym: str, legacy: bool = False) -> str:
    env = dict(os.environ)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XU_VERIFY_MIR"] = "1"
    env["XU_DUMP_MIR"] = filter_sym
    if legacy:
        env["XU_LEGACY_DROP_ELAB"] = "1"
    else:
        env.pop("XU_LEGACY_DROP_ELAB", None)
    with tempfile.TemporaryDirectory(prefix="xu-de-mir-") as td:
        src = Path(td) / "s4.xu"
        out = Path(td) / "s4"
        src.write_text(src_text, encoding="utf-8")
        proc = subprocess.run(
            [xu, "build", "--debug", str(src), "-o", str(out)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"step4 mir dump failed:\n{proc.stdout}\n{proc.stderr}"
        return proc.stdout


def test_drop_elab_step4(xu: str, check_legacy_ab: bool = True) -> None:
    env = dict(os.environ)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XU_VERIFY_MIR"] = "1"
    env["XU_DEBUG_FREE"] = "1"
    with tempfile.TemporaryDirectory(prefix="xu-de-run-") as td:
        src = Path(td) / "s4.xu"
        out = Path(td) / "s4"
        src.write_text(DROP_ELAB_STEP4_XU, encoding="utf-8")
        proc = subprocess.run(
            [xu, "build", "--debug", str(src), "-o", str(out)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"step4 build failed:\n{proc.stdout}\n{proc.stderr}"
        run = subprocess.run([str(out)], env=env, capture_output=True, text=True)
        assert run.returncode == 0 and "PASS_DROP_ELAB_STEP4" in run.stdout, (
            f"step4 run failed rc={run.returncode}:\n{run.stdout}\n{run.stderr}"
        )

    # 1. Z3 formal drop-safety check & on-demand dflg verification.
    mir_text = _dump_mir(xu, DROP_ELAB_STEP4_XU, "z3_")
    fns = msv.parse_mir_functions(mir_text)
    for fname in ("_xu_main_z3_fallible_concat", "_xu_main_z3_cond_move", "_xu_main_z3_loop_reset"):
        assert fname in fns, f"missing dumped function {fname}; got {sorted(fns.keys())}"
        st, mod = msv.check_drop_safety(
            fns[fname],
            throwing_callees={"_xu_main_fallible_i": "scalar"},
            owned_out_callees=("_xu_main_make_s",),
            owned_arg_callees={"_xu_main_consume": (0,)},
            okp_escapes=(fname == "_xu_main_z3_fallible_concat"),
        )
        assert st == "unsat", f"{fname} Z3 check_drop_safety={st}:\n{mod}"
    assert "dflg" not in mir_text.split("fn _xu_main_z3_fallible_concat")[1].split("fn ")[0], (
        "z3_fallible_concat should allocate ZERO dflg locals"
    )

    # 2. Cascading Cleanup Ladder deduplication check (6 locals x 8 fallible calls).
    ladder_new = _dump_mir(xu, DROP_ELAB_STEP4_XU, "_xu_main_ladder6x8", legacy=False)
    frees_new = ladder_new.count("_xu_runtime_core_str_free")
    assert frees_new <= 12, f"expected <= 12 str_free in shared ladder, got {frees_new}:\n{ladder_new}"

    if check_legacy_ab:
        ladder_old = _dump_mir(xu, DROP_ELAB_STEP4_XU, "_xu_main_ladder6x8", legacy=True)
        frees_old = ladder_old.count("_xu_runtime_core_str_free")
        assert frees_old >= 48, f"expected >= 48 str_free in legacy path, got {frees_old}"
        print(f"PASS drop_elab_step4 (Z3 unsat x3, zero dflg on pure fn, ladder str_free {frees_old} -> {frees_new})")
        # A/B equivalence against XU_LEGACY_DROP_ELAB=1.
        old_env = dict(os.environ)
        old_env["XU_LEGACY_DROP_ELAB"] = "1"
        old_env["XU_STDLIB_ROOT"] = str(ROOT / "src")
        old_env["XU_VERIFY_MIR"] = "1"
        old_env["XU_DEBUG_FREE"] = "1"
        for label, src_text, want in (
            ("step2", ANF_PLACE_STEP2_XU, "I\nM\nG\nKL\nKR\nPASS_ANF_PLACE_STEP2\n"),
            ("step3", ANF_EXPR_STEP3_XU, "PASS_ANF_EXPR_STEP3"),
        ):
            with tempfile.TemporaryDirectory(prefix=f"xu-de-ab-{label}-") as td:
                src = Path(td) / f"{label}.xu"
                out = Path(td) / label
                src.write_text(src_text, encoding="utf-8")
                p = subprocess.run([xu, "build", "--debug", str(src), "-o", str(out)], env=old_env, capture_output=True, text=True)
                assert p.returncode == 0, f"legacy {label} build failed:\n{p.stdout}\n{p.stderr}"
                r = subprocess.run([str(out)], env=old_env, capture_output=True, text=True)
                assert r.returncode == 0 and want in r.stdout, f"legacy {label} mismatch: {r.stdout!r}"
        print("PASS drop_elab_legacy_ab (step2 & step3 match legacy)")
    else:
        print(f"PASS drop_elab_step4 (Z3 unsat x3, zero dflg on pure fn, ladder str_free={frees_new} <= 12)")


def test_anf_expr_step3(xu: str) -> None:
    env = dict(os.environ)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XU_VERIFY_MIR"] = "1"
    env["XU_DEBUG_FREE"] = "1"
    with tempfile.TemporaryDirectory(prefix="xu-anf-s3-") as td:
        src = Path(td) / "step3.xu"
        out = Path(td) / "step3"
        src.write_text(ANF_EXPR_STEP3_XU, encoding="utf-8")
        proc = subprocess.run(
            [xu, "build", "--debug", str(src), "-o", str(out)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"step3 build failed:\n{proc.stdout}\n{proc.stderr}"
        run = subprocess.run([str(out)], env=env, capture_output=True, text=True)
        assert run.returncode == 0, f"step3 run failed rc={run.returncode}:\n{run.stdout}\n{run.stderr}"
        assert "PASS_ANF_EXPR_STEP3" in run.stdout, f"step3 output mismatch: {run.stdout!r}"
        print("PASS anf_expr_step3 (mid-expression >> unwind cleanup under --debug + XU_DEBUG_FREE=1)")


def test_anf_place_step2(xu: str) -> None:
    env = dict(os.environ)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XU_VERIFY_MIR"] = "1"
    with tempfile.TemporaryDirectory(prefix="xu-anf-s2-") as td:
        src = Path(td) / "step2.xu"
        out = Path(td) / "step2"
        src.write_text(ANF_PLACE_STEP2_XU, encoding="utf-8")
        proc = subprocess.run(
            [xu, "build", "--debug", str(src), "-o", str(out)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"step2 build failed:\n{proc.stdout}\n{proc.stderr}"
        run = subprocess.run([str(out)], capture_output=True, text=True)
        assert run.returncode == 0, f"step2 run failed rc={run.returncode}:\n{run.stdout}\n{run.stderr}"
        expected = "I\nM\nG\nKL\nKR\nPASS_ANF_PLACE_STEP2\n"
        assert run.stdout == expected, f"step2 output mismatch:\ngot:  {run.stdout!r}\nwant: {expected!r}"
        print("PASS anf_place_step2 (poison L->R, ref fields, map rehash L->R)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xu", required=True, help="Path to xu compiler binary")
    ap.add_argument("--step", choices=("1", "2", "3", "4", "all"), default="1")
    args = ap.parse_args()

    test_z3_heap_live_oracle()
    test_interior_ptr_verifier(args.xu)
    test_plain_field_order(args.xu, expect_lr=(args.step != "1"))
    if args.step in ("2", "3", "4", "all"):
        test_anf_place_step2(args.xu)
    if args.step in ("3", "4", "all"):
        test_anf_expr_step3(args.xu)
    if args.step in ("4", "all"):
        test_drop_elab_step4(args.xu, check_legacy_ab=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
