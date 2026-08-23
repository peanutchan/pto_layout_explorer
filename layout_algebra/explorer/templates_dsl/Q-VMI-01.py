"""Q-VMI-01 editable PTO DSL.

Shape contract (host drives tile/problem; VMI ISA width is fixed)::

    E      total elems          → kernel.compile(E=…)
    BLOCK  tile size (k·VL)     → kernel.compile(BLOCK=…)
    VL     = 256                fixed A5 bf16 vector length (VMI always)
    G      = 8                  fixed group count (VMI always)

Examples of legal BLOCK: 256, 512, 768, 1024, 2048 (= 256×1/2/3/4/8).

    n_tiles      = E // BLOCK
    vl_per_tile  = BLOCK // VL
    n_scale      = (E // VL) * G     # one G-group scale vector per VL slice

Outer residency story is still ``for t in range(E // BLOCK)``. Each outer
iteration transfers the complete BLOCK between GM and UB exactly once.
Inside each resident tile, VMI work is always VL=256 / G=8 slices::

    for v in range(BLOCK // VL):
        … create_mask(VL) / vcmax(group=G) / vbrc(size=VL, group=G) …

IMPORTANT for VPTO:
  Do NOT hoist ``pto.vmi.create_mask`` above the tile/VL loops. Masks must
  be created inside each VL iteration or PTOAS rejects with
  ``pset_b32 ... cannot have external users``.

Keep the ``# @layout-site`` comments: they are stable source anchors.
"""

from ptodsl import pto

# Fixed VMI ISA parameters — not host-specialized.
VL = 256
G = 8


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
    *,
    E: pto.const_expr = 256,
    BLOCK: pto.const_expr = 256,
):
    # BLOCK is the GM↔UB residency tile. The inner VF loop addresses fixed
    # VL=256 slices within these UB buffers.
    vl_per_tile = BLOCK // VL
    scales_per_tile = vl_per_tile * G
    src = pto.alloc_tile(shape=[1, BLOCK], dtype=pto.bf16)
    scales = pto.alloc_tile(shape=[1, scales_per_tile], dtype=pto.f32)
    out = pto.alloc_tile(shape=[1, BLOCK], dtype=pto.ui8)
    c0 = pto.const(0, dtype=pto.index)
    c_half = pto.const(VL // 2, dtype=pto.index)
    scale_bytes = scales_per_tile * 4
    out_bytes = BLOCK

    # Tile loop owns GM↔UB residency. The algebra scheduler can fission the
    # inner VF loop at compact-store→expand while keeping this BLOCK resident.
    for t in range(E // BLOCK):
        elem = t * BLOCK
        scale_i = t * scales_per_tile
        src_tile_gm = pto.addptr(src_gm, elem)
        scale_tile_gm = pto.addptr(scale_gm, scale_i)
        out_tile_gm = pto.addptr(out_gm, elem)

        # One whole-BLOCK input transfer, not one transfer per VF.
        pto.mte_gm_ub(
            src_tile_gm, src.as_ptr(), 0, BLOCK, nburst=(1, BLOCK, BLOCK)
        )
        pto.set_flag("MTE2", "V", event_id=0)
        pto.wait_flag("MTE2", "V", event_id=0)

        # Pad each fixed-width VMI slice while BLOCK is resident, then publish
        # all pad stores with one barrier before the VF compute loop.
        for p in range(vl_per_tile):
            pad_offset = p * VL + c_half
            # Only the upper half is padding. A size=VL store here would span
            # into the next VF slice (and run beyond the BLOCK on the last VF).
            pad = pto.vmi.vbrc(pto.bf16(1.0), size=VL // 2)
            pto.vmi.vstore(pad, src.as_ptr(), pad_offset)
        pto.mem_bar("VST_VLD")

        # This is the VF loop targeted by layout-algebra StageSplit/fission.
        for v in range(vl_per_tile):
            # Keep VMI values inside this iteration's VPTO vector scope.
            mask = pto.vmi.create_mask(VL, size=VL)
            gmask = pto.vmi.create_mask(G, size=G)
            vf_offset = v * VL
            vf_scale_offset = v * G

            x_bf16 = pto.vmi.vload(src.as_ptr(), vf_offset, size=VL)
            x = pto.vmi.vcvt(x_bf16, pto.f32)
            absolute = pto.vmi.vabs(x, mask)

            # @layout-site compact
            maximum = pto.vmi.vcmax(absolute, mask, group=G)
            max_i8 = pto.vmi.vbrc(pto.f32(127.0), size=G)
            scale = pto.vmi.vdiv(maximum, max_i8, gmask)

            # @layout-site compact-store
            # StageSplit cuts here (VF0 ends). KeepLive keeps ``scale`` live past this edge.
            pto.vmi.vstore(
                scale, scales.as_ptr(), vf_scale_offset, group=G, stride=1
            )

            # @layout-site expand
            # StageSplit+e2b rewrites this to UB reload after mem_bar; KeepLive+vbrc keeps SSA.
            scale_vec = pto.vmi.vbrc(scale, size=VL, group=G)
            scaled = pto.vmi.vdiv(x, scale_vec, mask)

            # Clamp to signed int8 range in f32. Do NOT rely on vcvt saturate="SAT"
            # here: f32→i32 SAT only clamps to ±2^31, not ±128. After this clamp,
            # convert with NOSAT and encode signed bytes as ui8 via +256 wrap.
            lo = pto.vmi.vbrc(pto.f32(-128.0), size=VL)
            hi = pto.vmi.vbrc(pto.f32(127.0), size=VL)
            clamped = pto.vmi.vmin(pto.vmi.vmax(scaled, lo, mask), hi, mask)
            quant_i32 = pto.vmi.vcvt(clamped, pto.i32, saturate="NOSAT")
            zero = pto.vmi.vbrc(pto.i32(0), size=VL)
            bias = pto.vmi.vbrc(pto.i32(256), size=VL)
            negative = pto.vmi.vcmp(quant_i32, zero, mask, "lt")
            wrapped = pto.vmi.vadd(quant_i32, bias, mask)
            byte_i32 = pto.vmi.vsel(negative, wrapped, quant_i32)
            byte = pto.vmi.vcvt(byte_i32, pto.ui8, saturate="NOSAT")

            # @layout-site pack
            pto.vmi.vstore(byte, out.as_ptr(), vf_offset)

        # One whole-tile output transfer after every VF has completed.
        pto.set_flag("V", "MTE3", event_id=0)
        pto.wait_flag("V", "MTE3", event_id=0)
        pto.mte_ub_gm(
            scales.as_ptr(),
            scale_tile_gm,
            scale_bytes,
            nburst=(1, scale_bytes, scale_bytes),
        )
        pto.mte_ub_gm(
            out.as_ptr(),
            out_tile_gm,
            out_bytes,
            nburst=(1, out_bytes, out_bytes),
        )
        pto.pipe_barrier(pto.Pipe.ALL)
