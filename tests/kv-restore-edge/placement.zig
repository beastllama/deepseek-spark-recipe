// Test-only. Run the actual fillOpen body through successful slot reservation,
// ending immediately before sequence allocation and all GPU or peer work.
test "fixture placement path uses measured native extents" {
    const g = std.testing.allocator;
    const m = try g.create(Model);
    defer g.destroy(m);
    m.cfg.window = 128;
    m.streams = 8;
    m.pool_cap = 786432;
    m.context_cap = 524288;
    m.eng.round_rows = 64;
    var ln: Lanes = .{ .gpa = g, .m = m, .peer = null, .fine_snapshot = true, .fine_snapshot_grid = 128 };
    defer ln.streams.deinit(g);
    defer ln.snaps.deinit(g);
    const ids = try g.alloc(u32, 237000);
    defer g.free(ids);
    @memset(ids, 1);
    var requests: [4]lanes.Stream = undefined;
    for (&requests, [_]usize{222000, 236000, 236128, 236256}) |*s, n| {
        s.* = try lanes.Stream.init(g, .{ .id = "offline", .prompt = ids[0..n], .max_new = 32768 });
        s.observe_admission = true;
    }
    defer for (&requests) |*s| s.deinit(g);
    const a = &requests[0];
    const b = &requests[1];
    const r = &requests[2];
    const q = &requests[3];
    try ln.fillOpen(a);
    try ln.fillOpen(b);
    const saved = ln.streams.get(b).?;
    var sn: Snap = .{ .id = 17, .at = 235008, .base = saved.base, .end = saved.end, .buf = undefined, .backed = true };
    try ln.snaps.append(g, &sn);
    ln.used[ln.streams.fetchRemove(a).?.value.slot] = false;
    ln.used[ln.streams.fetchRemove(b).?.value.slot] = false;
    r.reuse.saved = &sn;
    q.reuse.saved = &sn;
    try std.testing.expect(ln.usable(&sn, r.prompt_len));
    try ln.fillOpen(r);
    const restored = ln.streams.get(r).?;
    if (fixture_candidate) {
        try ln.fillOpen(q);
    } else {
        try std.testing.expectError(error.ContextFull, ln.fillOpen(q));
    }
    const p = q.admission_placement;
    std.debug.print("GEOMETRY {d} {d} {d} {d} {d}\n", .{ saved.base, restored.base, p.free, p.largest, p.wanted });
    try std.testing.expect(p.observed and p.live == 1 and p.free == 516096 and p.wanted == 270336);
    try std.testing.expect(p.largest == (if (fixture_candidate) @as(usize, 516096) else 260096));
    try std.testing.expect(!sn.stale and ln.usable(&sn, q.prompt_len));
}
