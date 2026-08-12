# T.Parallel / T.reduce / T.fill 如何映射到 VMI

> 本文回答一个问题：**为什么** DSL 里的 `T.Parallel`、`T.reduce`、`T.fill` 能映射成 VMI 指令,而且语义不变。
>
> 真实代码取自 [TileKernels-Nightly](https://github.com/.../TileKernels-Nightly)(cuda.py,宏写法)和 [TileKernels-vmi](https://github.com/.../TileKernels-vmi)(vmi.py,手写 `T.vmi.*`)成对的算子。
>
> 每个例子讲三段:**DSL 原语 → 展开后的 TIR(中间表示)→ VMI(目标)**。TIR 是编译变换的中间站,看懂 TIR 就看懂了"原语怎么被拆解、lowering 怎么接手"。

---

## 1. 为什么能映射:三个 op 都是"读-算-写"

VMI 是**逻辑向量抽象**。一个 VMI 寄存器 `vreg<L×T>` 表示 L 个 T 类型数据的逻辑向量——物理上放哪些寄存器、怎么排布,由 `pto.as` 决定,IR 层不用管。

IR 层只做三件事:

- **读**:`vload`,把内存装进 vreg
- **算**:`vadd`/`vmul`(逐元素)、`vcmax`/`vcadd`(归约)、`vbrc`(广播)
- **写**:`vstore`,把 vreg 存回内存

而 `T.Parallel`、`T.reduce`、`T.fill` 三个 op,拆到底都是**对一组数据做读-算-写**:

| DSL op | 读 | 算 | 写 |
|---|---|---|---|
| `T.Parallel` | 读一组 | 逐元素算(无跨元素依赖) | 写回 |
| `T.reduce` | 读一组 | 跨元素归约(压成标量) | 写标量 |
| `T.fill` | — | 广播一个标量 | 写满 |

每一步都有对应的 VMI 原语,原语之间的输出类型(vreg / 标量 / mask)能接上,**组合是封闭的**。这就是映射成立的原因。

### 三个 op 在 TIR 里长什么样

`T.Parallel` / `T.reduce` / `T.fill` 是 DSL 宏,展开后在 TIR 里是**不同的 IR 结构**,lowering pass 要分别识别:

| DSL op | TIR 结构 | 关键标记 |
|---|---|---|
| `T.Parallel(ext)` | `For(ForKind::kParallel, ...)` 循环,body 是 `BufferStore` | `kind=kParallel` |
| `T.reduce(src, dst, type, dim)` | `Evaluate(call_intrin("tl.tileop.reduce", src_region, dst_region, type, dim, clear))` | Op key `tl.tileop.reduce` |
| `T.fill(buf, val)` | `Evaluate(call_intrin("tl.tileop.fill", buf_region, val))` | Op key `tl.tileop.fill` |

> **注意 `T.reduce` 不嵌在 `T.Parallel` 里**。`T.reduce` 在 `T.SimdVF()` 块内直接展开成一条独立的 `Evaluate` 语句;`T.Parallel` 展开成 `kParallel` 循环,循环体是 `BufferStore`。两者是并列语句,不是嵌套关系。

下面每个 op 用一个真实算子讲三段:DSL → TIR → VMI。

---

## 2. T.Parallel → 逐元素三段

`T.Parallel` 本质就是"读一组、逐元素算、写回"。元素之间没有依赖,各自独立。

### DSL 原语

cuda.py 侧([per_token_cast_cuda.py:214](https://github.com/.../TileKernels-Nightly/blob/main/tile_kernels/quant/per_token_cast_cuda.py#L214)):

```python
for i, j in T.Parallel(block_m, block_k):
    out_fragment_or_shared[i, j] = x_fragment[i, j] * sf_inv_fragment[i, j // num_per_channels]
```

一句话:每个元素 = 输入 × 缩放系数,逐元素乘,写回。

### 展开后的 TIR

`T.Parallel(block_m, block_k)` 展开成嵌套两个 `For(ForKind::kParallel)`,body 是一条 `BufferStore`,store 的 value 是表达式树(叶子是 `BufferLoad`,内部节点是算术 op):

```
// T.Parallel(block_m, block_k) → 嵌套 kParallel 循环
for i in range(0, block_m, kind=Parallel):
    for j in range(0, block_k, kind=Parallel):
        // BufferStore: store value 是表达式树
        out[i, j] = x[i, j] * sf_inv[i, j // num_per_channels]
        //              ^load(依赖内层 j=vreg 维)  ^load(j 不依赖,跨步→广播)
```

lowering pass 做的事:
1. 识别内层(连续、stride=1)循环为 **vreg 维**,外层为 serial 维;
2. body 里依赖 vreg 维的 `BufferLoad` → `vload` 整段读;不依赖的(跨步/标量)→ `vload(dist_mode='brc')` 广播读;
3. store 的 value 表达式树分解成 eltwise op;
4. `BufferStore` → `vstore`。

### VMI

vmi.py 侧([per_token_cast_vmi.py:171](https://github.com/.../TileKernels-vmi/blob/main/tile_kernels_vmi/quant/per_token_cast_vmi.py#L171) bf16 路径的量化段):

```python
x_bf = T.vmi.vload(x_ub[i, col], size=VL)                          # 读:内层连续 → vload
y_bf = T.vmi.vmul(x_bf, recip_v, mask256_q)                        # 算:表达式树的 * 节点 → vmul
T.vmi.vstore(
    T.vmi.vcvt(
        T.vmi.vcvt(y_bf, 'float32'),
        'float8_e4m3fn', rounding='R', saturate='SAT',
    ),                                                             # 算:cast 节点 → vcvt
    q_ub[i, col], mask256_q,                                       # 写:BufferStore → vstore
)
```

TIR 的 `BufferLoad → vload`、`Mul → vmul`、`Cast → vcvt`、`BufferStore → vstore`,表达式树的每个节点都映射到一个 eltwise 原语。`T.Parallel` 表达的"每个元素独立计算"和 VMI 的逐元素三段一一对应。

> **mask 的位置**:注意 `vload` 不带 mask,而 `vmul`/`vstore` 带 `mask256_q`。这是因为 `vload` 指令本身没有 mask 输入——尾部不对齐时,tail mask 挪到消费它的 compute 或 store 上。这是 spec 定义的,不是缺口。

---

## 3. T.reduce → 归约,有两条路径

归约的本质是"把一组数据压成更少的标量"。`T.reduce_max` 压成 max,`T.reduce_sum` 压成 sum。

映射时有两条路,**选哪条看归约轴能不能在寄存器里静态展开**:

### 路径 A:vcmax/vcadd {group} 一次归约

**适用**:归约轴是连续尾维,长度能切成 G 段(G ∈ {1,2,4,8}),每段归约成 1 个标量。

#### DSL 原语

cuda.py 侧([per_token_cast_cuda.py:190](https://github.com/.../TileKernels-Nightly/blob/main/tile_kernels/quant/per_token_cast_cuda.py#L190)):

```python
x_fragment_reshaped = T.reshape(x_fragment, [block_m, num_groups, num_per_channels])
T.reduce_absmax(x_fragment_reshaped, amax_fragment, dim=2)   # 沿连续尾维归约
```

每行 L=256 切成 8 段(每段 32),沿尾维归约 → 每行出 8 个 amax 标量。reshape 把归约轴挪到连续尾维,是让切段对齐归约轴的使能步骤。

#### 展开后的 TIR

`T.reduce_absmax` 展开成一条独立的 `Evaluate` 语句,调用 `tl.tileop.reduce` intrinsic:

```
// T.reduce_absmax(reshape(x, [M, 8, 32]), amax_frag, dim=2) → 一条 Evaluate
%r = tl.tileop.reduce(
    %x_reshaped_region,        // src: [M, 8, 32], access=r
    %amax_region,              // dst: [M, 8],     access=w
    "absmax",                  // reduce_type
    dim=2,                     // 沿第 2 维(连续尾维)
    clear=true                 // 先初始化
)
```

lowering pass 做的事:
1. 读 `reduce_type="absmax"` → 先 `vand`/`vabs`(取绝对值)再归约;
2. 归约维 dim=2 是连续尾维,每段 32 个元素 → `group = 8`(256/32),`vcmax{group=8}` 一次把每段压成 1 个标量;
3. 结果是 8 个标量 → `vstore{stride=1, group=8}` slot store。

#### VMI

vmi.py 侧([per_token_cast_vmi.py:143](https://github.com/.../TileKernels-vmi/blob/main/tile_kernels_vmi/quant/per_token_cast_vmi.py#L143)):

```python
abs_u = T.vmi.vand(x_u, abs_mask, mask256)        # absmax: 先取绝对值(逐元素)
max_u = T.vmi.vcmax(abs_u, mask256, group=8)       # tl.tileop.reduce("absmax", dim=2) → vcmax{group=8} → V<8>
T.vmi.vstore(ue, sf_ub[i, sf_off], stride=1, group=8)  # 8 标量 → slot store
```

TIR 的 `tl.tileop.reduce("absmax", dim=2)` → `vand`(abs) + `vcmax{group=8}`。`group=8` 把 256 个元素切成 8 段(每段 32),每段归约出 1 个 max,产出 `V<8>` 的 compact 向量——正好是 cuda 侧 `reduce_absmax` 沿尾维归约的 8 个标量。

> **group 是段数**:`L = group × 段长`,这里 `256 = 8 × 32`。`group` 不是行数,是把逻辑向量切成几段。
>
> **写标量用 slot store**:归约出的 G 个标量要落回内存时,用 `vstore{stride=1, group=G}`——G 个标量按间距 1 连续放下(每段恰好 1 个元素,所以 stride=段长=1)。

### 路径 B:寄存器内滚动累加

**适用**:归约轴太长、跨循环、或需要融合乘加时——留在寄存器里逐段累加。

这条不用 Group5 的 `vcmax/vcadd`,而用 **Group3 逐元素** `vmax`/`vadd` + 外层循环。每读一段,和寄存器里的累加器做逐元素 max/add,循环走完整个轴,累加器里就是归约结果。融合乘加用 `vmula`:`acc = vmula(acc, x, w)` 一次完成 `acc += x*w`,省一次 vload。

#### DSL 原语

cuda.py 侧([pre_apply_mix_cuda.py:72](https://github.com/.../TileKernels-Nightly/blob/main/tile_kernels/mhc/pre_apply_mix_cuda.py#L72)):

```python
mgl = T.alloc_reducer(mhc, T.float32, replication='all')
T.fill(mgl, 0)                                              # 累加器清零
for i0_h in T.Pipelined(h // h_blk, ...):                   # 跨 h_blk 循环
    for i_mhc, i1_h in T.Parallel(mhc, h_blk):
        mgl[i_mhc] += ogl[i1_h] * xl[i_mhc, i1_h]           # 跨循环累加(融合乘加)
```

每个 mix 的梯度 = Σ(ograd × x) 跨所有 h_blk 循环。`T.fill` 清零 + `T.Parallel` 里 `+=` 跨循环累加 + `T.finalize_reducer` 收尾。

#### 展开后的 TIR

这里 `T.reduce` 不是显式的 `tl.tileop.reduce`,而是**隐式归约**——归约语义藏在 `T.Parallel` 循环体里的 `+=`(累加 store)中。TIR 里它是 `kParallel` 循环 + `BufferStore` 带累加语义:

```
// T.fill(mgl, 0) → Evaluate(tl.tileop.fill(mgl_region, 0))
// T.Parallel(mhc, h_blk) 循环体里 mgl[i_mhc] += ... 是累加 store
for i0_h in range(0, h // h_blk, kind=Pipeline):        // 跨 h_blk 循环
    for i_mhc in range(0, mhc, kind=Parallel):
        for i1_h in range(0, h_blk, kind=Parallel):
            mgl[i_mhc] = mgl[i_mhc] + ogl[i1_h] * xl[i_mhc, i1_h]
            //           ^load(累加器,跨循环携带)  ^load  ^load
```

lowering pass 做的事:
1. 识别 `mgl[i_mhc]` 是跨循环携带的累加器 → `alloc_var`(可变 vreg);
2. `T.fill(mgl, 0)` → `vbrc(0)` 初始化累加器;
3. 循环体的 `Mul + Add` → `vmula`(融合乘加,一条指令完成 `acc += x*w`);
4. 循环结束后,累加器是 64 lane 的向量 → `vcadd{group=1}` 压成 1 个标量。

#### VMI

vmi.py 侧([pre_apply_mix_vmi.py:192](https://github.com/.../TileKernels-vmi/blob/main/tile_kernels_vmi/mhc/pre_apply_mix_vmi.py#L192)):

```python
acc = T.vmi.alloc_var(T.float32, size=_VEC)                  # 累加器(T.fill 初始化)
acc = T.vmi.vload(mix_grad_acc[m, 0], size=_VEC)             # 取上一轮 acc(跨循环携带)
for c in T.serial(num_chunks):                               # 跨 chunk 循环
    og = T.vmi.vcvt(T.vmi.vload(o_grad_ub[col], ...), 'float32')
    xf = T.vmi.vcvt(T.vmi.vload(x_ub[m, col], ...), 'float32')
    acc = T.vmi.vmula(acc, og, xf, mask)                     # Mul+Add → vmula(融合: acc += og*xf)
T.vmi.vstore(acc, mix_grad_acc[m, 0], mask)                  # 写回 acc
# 循环结束:把 64 lane 压成 1 个标量
red = T.vmi.vcadd(T.vmi.vload(mix_grad_acc[ri, 0], size=_VEC), mask64, group=1, reassoc=True)
T.vmi.vstore(red, mix_grad_ub[ri], group=1, stride=1)        # slot store
```

TIR 的累加 store(`+=`) → `vmula`(融合乘加),`T.serial` 循环跨 chunk 累加,最后 `vcadd{group=1}` 把 64 个 lane 压成 1 个标量。`group=1` 意味着整段当成 1 段归约。`reassoc=True` 是 fp 求和的关联性标记。

> **alloc_var vs alloc_local**:累加器用 `alloc_var`(循环携带,可变)承载;如果用静态索引(`posts[0]`/`combs[1]`...),用 `alloc_local`。两者都是寄存器载体,选哪个看索引是否编译期常量。

---

## 4. T.fill → 广播初始化

`T.fill` 本质是"把一个标量值铺满整组"。

### DSL 原语 → TIR → VMI

| 阶段 | 代码 |
|---|---|
| **DSL** | `T.fill(mgl, 0)` |
| **TIR** | `Evaluate(tl.tileop.fill(mgl_region, 0))` |
| **VMI** | `vstore(vbrc(0.0, size=64), mgl[...], mask)` |

TIR 的 `tl.tileop.fill` 接收一个 buffer region 和一个标量 value。lowering 把标量 value 用 `vbrc`(标量→向量)广播成满向量,再 `vstore` 写满 region。如果只是初始化寄存器累加器,直接 `alloc_var = vbrc(0)` 即可,不一定要写内存。

### 真实例子:pre_apply_mix bwd 的 acc 清零

cuda 侧 `T.fill(mgl, 0)`(见上例)。

vmi.py 侧([pre_apply_mix_vmi.py:183](https://github.com/.../TileKernels-vmi/blob/main/tile_kernels_vmi/mhc/pre_apply_mix_vmi.py#L183)):

```python
for zi in range(mhc):
    T.vmi.vstore(T.vmi.vbrc(T.float32(0.0), size=_VEC), mix_grad_acc[zi, 0], mask)
```

`vbrc(0.0, size=64)` 把标量 0.0 广播成 64 个 lane 的向量,`vstore` 写满 acc 区域——就是 `T.fill` 的语义。

---

## 5. 数据怎么在 op 之间传

DSL 里 `T.reduce` 写一个 buffer,`T.Parallel` 读同一个 buffer,靠命名连接。问题是:这个 buffer 物理上放哪?两种放法:

**方案 A:UB 中转**(简单,但多一趟往返)
```
reduce 算完 → vstore 到 UB → parallel 再 vload 从 UB 读
```

**方案 B:寄存器直通**(高效,推荐)
```
reduce 算完 → 结果留在 vreg → parallel 直接用 vbrc 展开这个 vreg
```

> **fragment 是寄存器直通的现成机制**。`T.alloc_fragment`(scope `local.fragment`)在 SimdVF 下映射到 vreg 寄存器层。`T.reduce` 写 fragment、后续 `T.Parallel` 读 fragment——跨 tile op 的寄存器传递,不落 buffer。fragment 只能被编译期常量索引(`frag[0]`, `frag[1]`...),reduce 写 `frag[k]`、parallel 读 `frag[k]`,索引相同就指向同一个物理寄存器,数据天然对得上。

### 真实例子对照:per_token_cast 的两种路径

同一个算子,bf16 和 fp32 走了不同方案:

**bf16 走 UB 中转**([per_token_cast_vmi.py:155](https://github.com/.../TileKernels-vmi/blob/main/tile_kernels_vmi/quant/per_token_cast_vmi.py#L155)):
```python
# reduce 段:把 recip(缩放倒数)存进 recip_ub
T.vmi.vstore(recip, recip_ub[i, tile * RECIP_SLOT], stride=1, group=8)
# ...另一个 VF...
# 量化段:从 recip_ub 读回,再广播
recip_v = T.vmi.vload(recip_ub[i, tile * RECIP_SLOT], size=VL, stride=1, dist_mode='brc', group=8)
```

**fp32 走寄存器直通**([per_token_cast_vmi.py:280](https://github.com/.../TileKernels-vmi/blob/main/tile_kernels_vmi/quant/per_token_cast_vmi.py#L280)):
```python
recip8 = T.vmi.vinterpret_cast(...)                 # 结果留在 vreg(8 个标量)
recip_v = T.vmi.vbrc(recip8, size=VL, group=8)     # 直接广播到 256 lane,不落 UB
T.vmi.vstore(T.vmi.vmul(values, recip_v, mask256), q_ub[i, col], ...)
```

> **`dist_mode='brc'` 是融合形式**:bf16 路径里的 `vload(..., dist_mode='brc')` 把"读 8 个标量 + 广播到 256 lane"合成一条指令,等价于 `vload` + `vbrc` 两步。fp32 路径因为结果已经在寄存器里,直接用独立的 `vbrc` 展开即可。

### 三阶段对照:reduce ↔ parallel 如何接上

```
意图 DSL                            TIR(宏展开后)                       VMI(hardware-bound)
─────────────────                  ─────────────────────────          ──────────────────────
T.reduce(S, m, "max", dim=1)   →   %r = tl.tileop.reduce(        →   %mx = vcmax %v, %mask
                                       S_region, m_region,              vstore %m[r], %mx, {group=1}
                                       "max", 1, clear)
for r in T.Parallel(ROWS):     →   for r in For(kParallel):      →   %row = vload %ub[r]
    for i in T.Parallel(W):           for i in For(kParallel):        %old = vload %m[r]{brc}
        out[r,i] = exp(S[r,i]-m[r])       buf[r,i] = ...            →   %p = vexpdif %row, %old, %mask
                                         (Parallel body)               vstore %out, %p, {group,stride}
```

---

## 6. 真实算子对照

对 TileKernels 里 cuda.py(宏写法)和 vmi(手写 `T.vmi.*`)成对的算子,逐条对照:

| 算子 | cuda 写法 | TIR 结构 | vmi 写法 | 走哪条路径 |
|---|---|---|---|---|
| `per_token_cast` (bf16) | `T.reduce_absmax(reshape, dim=-1)` + `T.Parallel` 量化 | `tl.tileop.reduce` + `For(kParallel)` | `vcmax(group=8)` + `vstore(stride=1,group=8)` + `vmul` | reduce 路径 A + parallel + UB 中转 |
| `per_token_cast` (fp32) | 同上 | 同上 | `vcmax(group=8)` + `vbrc` 直通 | reduce 路径 A + parallel + 寄存器直通 |
| `per_block_cast` (bf16) | `T.reduce_max(dim=2)` | `tl.tileop.reduce` | `vcmax(group=8)` + `vmul` | reduce 路径 A |
| `per_block_cast` (fp32) | `T.reduce_max(dim=2)` | `tl.tileop.reduce` | 双路 `vcmax(group=1)` | reduce 路径 A(group=1 特例) |
| `per_channel_cast` | `T.clear` + 循环 `T.max` | `tl.tileop.fill` + `For(kParallel)` 累加 store | `alloc_var` + `vmax` 滚动 + `vintlv` | reduce 路径 B |
| `post` | `T.Parallel` + `+=` | `For(kParallel)` 累加 store | `alloc_local` + `vmula` 融合累加 | reduce 路径 B |
| `pre_apply_mix` | `T.fill(mgl,0)` + `T.Parallel` `+=` | `tl.tileop.fill` + `For(kParallel)` 累加 store | `alloc_var` + `vmula` + `vcadd(group=1)` | reduce 路径 B + T.fill |

几个要点:

1. **group 是段数,不是行数**。per_token_cast 的 `group=8` 是把 L=256 切成 8 段,不是 8 行。
2. **两条归约路径并存**。`vcmax{group}` 一次归约(路径 A)和 `vmula`/`vmax` 循环累加(路径 B)都是 `T.reduce` 的合法编码,选哪条看归约轴能否静态展开。
3. **reshape 是使能步骤**。归约前把归约轴挪到连续尾维,`vcmax{group}` 的切段才落在归约轴上。

---

## 附:原语覆盖

每个 op 拆成读-算-写,每段都有原语:

| DSL op 成分 | TIR 结构 | VMI 原语 |
|---|---|---|
| 读 / 写 | `BufferLoad` / `BufferStore` | `vload` / `vstore` |
| 逐元素算(T.Parallel 表达式) | 表达式树(`Add`/`Mul`/`Cast`/`Call`) | `vadd`/`vsub`/`vmul`/`vdiv`/`vmax`/`vmin`/`vabs`/`vexp`/`vand`/`vor`/`vxor`/`vcmp`/`vsel`/`vcvt` |
| 归约(T.reduce) | `Evaluate(tl.tileop.reduce(...))` | `vcadd`/`vcmax`/`vcmin`(路径 A);`vmax`/`vadd`/`vmula` 循环(路径 B) |
| 广播(T.fill、归约回广播) | `Evaluate(tl.tileop.fill(...))` | `vbrc` |
| 非对齐 tail | — | `create_mask` |

归约类型映射:`sum → vcadd`(fp 加 `reassoc`)、`max → vcmax`、`min → vcmin`、`absmax → vand/vabs + vcmax`、`abssum → vabs + vcadd`。每段输出类型和下一段输入匹配,组合封闭。
