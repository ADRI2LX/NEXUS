import XCTest
@testable import NexusDrafts

final class LocalLockStateTests: XCTestCase {
    func testSessionsAreIndependent() throws {
        var state = LocalLockState(enabled: true)
        XCTAssertTrue(state.locked("a"))
        let token = try XCTUnwrap(state.begin("a"))
        XCTAssertNil(state.begin("a"))
        XCTAssertTrue(state.finish("a", token: token, success: true))
        XCTAssertFalse(state.locked("a"))
        XCTAssertTrue(state.locked("b"))
        state.lock("a")
        XCTAssertTrue(state.locked("a"))
    }
    func testCancelledOrStaleAuthenticationCannotUnlock() throws {
        var state = LocalLockState(enabled: true)
        let old = try XCTUnwrap(state.begin("a"))
        state.lock("a")
        let current = try XCTUnwrap(state.begin("a"))
        XCTAssertFalse(state.finish("a", token: old, success: true))
        XCTAssertTrue(state.locked("a"))
        XCTAssertFalse(state.finish("a", token: current, success: false))
        XCTAssertTrue(state.locked("a"))
    }
    func testEnableAndDisableResetSessions() throws {
        var state = LocalLockState(enabled: false)
        XCTAssertFalse(state.locked("a"))
        XCTAssertNil(state.begin("a"))
        state.setEnabled(true)
        let token = try XCTUnwrap(state.begin("a"))
        state.setEnabled(false)
        state.setEnabled(true)
        XCTAssertFalse(state.finish("a", token: token, success: true))
        XCTAssertTrue(state.locked("a"))
    }

    func testGlobalLockRevokesAuthorizedScenesAndPendingRequests() throws {
        var state = LocalLockState(enabled: true)
        let a = try XCTUnwrap(state.begin("a"))
        XCTAssertTrue(state.finish("a", token: a, success: true))
        let b = try XCTUnwrap(state.begin("b"))
        state.lockAll()
        XCTAssertTrue(state.locked("a"))
        XCTAssertTrue(state.locked("b"))
        XCTAssertFalse(state.finish("b", token: b, success: true))
        let fresh = try XCTUnwrap(state.begin("b"))
        XCTAssertTrue(state.finish("b", token: fresh, success: true))
        XCTAssertTrue(state.locked("a"))
    }
    func testRepeatedGlobalLockIsSafeAndDisabledGateStaysDisabled() throws {
        var state = LocalLockState(enabled: false)
        state.lockAll()
        XCTAssertFalse(state.locked("a"))
        state.setEnabled(true)
        let pending = try XCTUnwrap(state.begin("a"))
        state.lockAll()
        state.lockAll()
        XCTAssertFalse(state.finish("a", token: pending, success: true))
        XCTAssertTrue(state.locked("a"))
    }
}
