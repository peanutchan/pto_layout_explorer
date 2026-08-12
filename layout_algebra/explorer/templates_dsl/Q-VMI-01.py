"""Q-VMI-01 editable PTO DSL.

The explorer compiles this source to unified ``pto.vmi`` IR before applying
layout algebra.  Keep the ``# @layout-site`` comments: they are stable source
anchors shown in the DSL → VMI → algebra → VPTO correlation pane.
"""

from ptodsl import pto


@pto.jit(
    name="vmi_dynamic_quant_pertoken_bf16_4x32_kernel",
    kernel_kind="vector",
    target="a5",
    backend="vpto",
    mode="explicit",
)
def vmi_dynamic_quant_pertoken_bf16_4x32_kernel(
    src_gm: pto.ptr(pto.bf16, "gm"),
    scale_gm: pto.ptr(pto.f32, "gm"),
    out_gm: pto.ptr(pto.ui8, "gm"),
):
    src = pto.alloc_tile(shape=[1, 256], dtype=pto.bf16)
    scales = pto.alloc_tile(shape=[1, 8], dtype=pto.f32)
    out = pto.alloc_tile(shape=[1, 256], dtype=pto.ui8)
    c0 = pto.const(0, dtype=pto.index)
    c128 = pto.const(128, dtype=pto.index)
    mask = pto.vmi.create_mask(256, size=256)

    pto.mte_gm_ub(src_gm, src.as_ptr(), 0, 256, nburst=(1, 256, 256))
    pto.set_flag("MTE2", "V", event_id=0)
    pto.wait_flag("MTE2", "V", event_id=0)
    pad = pto.vmi.vbrc(pto.bf16(1.0), size=256)
    pto.vmi.vstore(pad, src.as_ptr(), c128)
    pto.mem_bar("VST_VLD")

    x_bf16 = pto.vmi.vload(src.as_ptr(), c0, size=256)
    x = pto.vmi.vcvt(x_bf16, pto.f32)
    absolute = pto.vmi.vabs(x, mask)

    # @layout-site compact
    maximum = pto.vmi.vcmax(absolute, mask, group=8)
    max_i8 = pto.vmi.vbrc(pto.f32(127.0), size=8)
    scale = pto.vmi.vdiv(maximum, max_i8, pto.vmi.create_mask(8, size=8))

    # @layout-site compact-store
    pto.vmi.vstore(scale, scales.as_ptr(), c0, group=8, stride=1)

    # @layout-site expand
    scale_vec = pto.vmi.vbrc(scale, size=256, group=8)
    scaled = pto.vmi.vdiv(x, scale_vec, mask)

    lo = pto.vmi.vbrc(pto.f32(-128.0), size=256)
    hi = pto.vmi.vbrc(pto.f32(127.0), size=256)
    clamped = pto.vmi.vmin(pto.vmi.vmax(scaled, lo, mask), hi, mask)
    quant_i32 = pto.vmi.vcvt(clamped, pto.i32, saturate="SAT")
    zero = pto.vmi.vbrc(pto.i32(0), size=256)
    bias = pto.vmi.vbrc(pto.i32(256), size=256)
    negative = pto.vmi.vcmp(quant_i32, zero, mask, "lt")
    wrapped = pto.vmi.vadd(quant_i32, bias, mask)
    byte_i32 = pto.vmi.vsel(negative, wrapped, quant_i32)
    byte = pto.vmi.vcvt(byte_i32, pto.ui8, saturate="SAT")

    # @layout-site pack
    pto.vmi.vstore(byte, out.as_ptr(), c0)

    pto.set_flag("V", "MTE3", event_id=0)
    pto.wait_flag("V", "MTE3", event_id=0)
    pto.mte_ub_gm(scales.as_ptr(), scale_gm, 16, nburst=(1, 16, 16))
    pto.mte_ub_gm(out.as_ptr(), out_gm, 128, nburst=(1, 128, 128))
    pto.pipe_barrier(pto.Pipe.ALL)
