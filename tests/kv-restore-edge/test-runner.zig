const std = @import("std");
const builtin = @import("builtin");

pub fn main() u8 {
    var failed: usize = 0;
    for (builtin.test_functions) |test_fn| {
        std.testing.allocator_instance = .init(std.heap.page_allocator, .{
            .canary = 0xc3a701ba,
            .check_write_after_free = true,
            .stack_trace_frames = 0,
        });
        std.testing.io_instance = .init(std.testing.allocator, .{ .async_limit = .nothing });
        std.testing.environ = .empty;
        if (test_fn.func()) |_| {
            std.debug.print("PASS {s}\n", .{test_fn.name});
        } else |err| switch (err) {
            error.SkipZigTest => std.debug.print("SKIP {s}\n", .{test_fn.name}),
            else => {
                failed += 1;
                std.debug.print("FAIL {s}: {s}\n", .{ test_fn.name, @errorName(err) });
            },
        }
        std.testing.io_instance.deinit();
        if (std.testing.allocator_instance.deinit() != 0) {
            failed += 1;
            std.debug.print("LEAK {s}\n", .{test_fn.name});
        }
    }
    return if (failed == 0) 0 else 1;
}
pub const panic = std.debug.FullPanic(panicAt);

fn panicAt(msg: []const u8, addr: ?usize) noreturn {
    std.debug.print("PANIC {s} at 0x{x}\n", .{ msg, addr orelse 0 });
    std.process.exit(2);
}
