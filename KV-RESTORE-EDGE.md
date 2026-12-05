# Packing backed KV restores at a free gap edge

On two DGX Sparks, a cached short request needed **270,336 contiguous KV rows**. The allocator had **516,096 rows free**, but its largest free gap held **260,096**. Restoring a longer request at the saved middle address had split the space.

The [patch](patches/kv-backed-restore-edge.patch) places an independently backed restore at the aligned left edge of the same free gap when the original placement would split it. Live allocations stay at their existing addresses. The patch leaves resident-only snapshots on their original path. It preserves snapshot identity, the rank wire format and the reservation size. This addresses a different allocator path from the [November 19 tightest-fit trial](KV-PLACEMENT-TRIAL.md).

## Measured result

One matched SparkDash 2.91.0 pair, original followed by candidate, on the same two-Spark DeepSeek-V4.1-Flash-1017 TP2 setup. Both arms used the pinned EAQ v1 weights and matching Keys, High reasoning, 524,288 context, a 32,768-token output allowance, a 786,432-row shared KV pool, a 1 GiB snapshot budget per rank and eight available lanes. This workload reaches two simultaneous requests.

| Metric | Original | Edge restore |
| --- | ---: | ---: |
| Short request contiguous placement refusals | 5 | 0 |
| Short request queue | 4.268 s | 0.030 s |
| Short request first visible answer text | 5.961 s | 1.931 s |
| Short request completion | 6.069 s | 2.152 s |
| Competing warm request completion | 5.722 s | 6.925 s |
| Longest SSE event gap on competing request | 58 ms | 901 ms |
| Both warm requests completed | 7.202 s | 6.931 s |
| Entire run including cold primers | 214.498 s | 212.832 s |

The short request finished **64.5% sooner**. The warm pair finished 3.8% sooner, while the competing request took 1.2 seconds longer. The full-run difference was 0.8%, small enough to be run-to-run variation. All four output token hashes matched, the JSON and recall checks passed, and each warm request reused 235,520 tokens in both arms. Tool use, eight-stream throughput and typical swarm completion time remain unmeasured by this fixture. [Per-request measurements](data/kv-backed-restore-edge-results.json)

## Reproduce the allocator result on CPU

Use Linux, including a Linux filesystem in WSL, and Zig 0.17.0. Reconstruct the verified [bounded short-request source](BOUNDED-SHORT-ADMISSION.md#reproduce-the-change), through its **source patch** on the pinned TensorFold revision `fbbc97132cd004237d9887b8d3185896efaedc5c`. The bounded-short preimage of `lanes.zig` exactly matches the file changed in the December 4 comparison. The complete measured runtime also includes separate changes after the bounded-short recipe.

From the recipe root, pass the original, unpatched reconstruction to the fixture:

```sh
python3 tests/kv-restore-edge/verify.py tensorfold --zig /path/to/zig
```

The fixture verifies all 1,120 files in the bounded-short source manifest. It tests the two allocator versions in temporary copies of the native source. It stops after slot reservation and checks that the original raises `ContextFull` while the patched allocator admits the same request. It requires no GPU, model assets, service or benchmark traffic. The fix preserves all 516,096 free rows as one contiguous gap in the constructed layout.

To inspect or build the patched source after checking the fixture:

```sh
git -C tensorfold apply --check --whitespace=error ../patches/kv-backed-restore-edge.patch
git -C tensorfold apply --whitespace=error ../patches/kv-backed-restore-edge.patch
sha256sum tensorfold/zig/src/families/dsv41/lanes.zig
```

The expected allocator digest is `5c366a189e00ce11ef39837103749d9ee6dc1b2c600664598387f111fce05c91`. Use the recipe’s [native build process](README.md#build). The measured trial used the rebuilt head and compatible follower with all 21 CUDA fatbins unchanged. Public verification covers the patch and CPU fixture. Independent GPU results and a byte-identical build are still pending.

## Recreate the timing workload in SparkDash

The measured pair used a local collector on SparkDash 2.91.0. Use a collector with first-delta arrival barriers and verify actual reservation geometry on your engine. The stock historical benchmark does not expose this four-request sequence.

1. Prime cold request **A** with enough synthetic filler to reserve 125 chunks of 2,048 rows. Ask for the JSON array of the integers 1 through 256 in order.
2. On A’s first reasoning or answer delta, submit cold request **B** with a distinct prefix that reserves 132 chunks. Put a synthetic key and count near the start, then ask for `{"ok":true}`. B must acquire its reservation while A is still live. Let both finish.
3. Send **R** with B’s retained prefix and a different suffix. Ask for the same integer array. On R’s first reasoning or answer delta, send **Q** using that shared prefix with another suffix. Ask for the original key and count as a JSON object. R and Q each reserve 132 chunks and should reuse the same retained snapshot. Both submissions followed the preceding first delta within 300 ms. Heartbeats alone do not count as deltas.
4. Keep the sampling settings identical across arms. The recorded run used temperature 0.7, top-p 1, top-k 20, seed 412251, High reasoning, a 32,768-token cap and natural completion. The synthetic prefixes used repeated ` harbor` filler. Check actual token counts and aligned reservations rather than computing them from character length. Require cold primers in each arm and matching cache reuse, prompt and output digests, structured answers and completion counts.
5. Record native free rows, largest eligible gap, refusal counts and queue time. Measure both warm completions and SSE gaps, both jobs’ elapsed time and the full run including priming. Discard mismatched arrivals, missing overlap, unrelated traffic, cache misses, malformed results or disconnected streams.

This patch targets the historical contiguous allocator. Newer TensorFold code uses a different [DeepSeek pool growth path](https://github.com/ashhart/TensorFold/blob/e02a3e4e1a647ae44c0b546cf9257e3ee153a85c/zig/src/families/deepseek_v41/pool_growth.zig). To compare a paged implementation, record eligible pages by rank and keep the same arrival and completion checks. [Upstream KV roadmap](https://github.com/ashhart/TensorFold/issues/2444)

Thanks to DeepSeek, Ash Hart and the TensorFold contributors, Albert Lee and the native TP2 contributors, Mia’s AI Lab and the SparkDash contributors, drowzeys and the other contributors credited in this recipe. [Full credits and license provenance](CREDITS.md)
