// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.24;

import "forge-std/Test.sol";
import "../src/AnchorRegistry.sol";

contract AnchorRegistryTest is Test {
    AnchorRegistry reg;
    address writer = address(0xA11CE);
    address stranger = address(0xBAD);
    bytes32 constant DESK = keccak256("desk");

    function setUp() public {
        reg = new AnchorRegistry(writer);
    }

    function test_writerAnchorsAndChains() public {
        vm.prank(writer);
        uint256 s1 = reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 3, 1, 3);
        assertEq(s1, 1);
        vm.prank(writer);
        uint256 s2 = reg.anchor(DESK, bytes32(uint256(2)), bytes32(uint256(1)), 2, 4, 5);
        assertEq(s2, 2);
        assertEq(reg.latestRoot(DESK), bytes32(uint256(2)));
        AnchorRegistry.Anchor memory a = reg.getAnchor(DESK, 2);
        assertEq(a.prevRoot, bytes32(uint256(1)));
        assertEq(a.count, 2);
        assertEq(a.lastRef, 5);
    }

    function test_strangerCannotAnchor() public {
        vm.prank(stranger);
        vm.expectRevert(AnchorRegistry.NotWriter.selector);
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 1, 1, 1);
    }

    function test_wrongPrevRejected() public {
        vm.prank(writer);
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 1, 1, 1);
        vm.prank(writer);
        vm.expectRevert(abi.encodeWithSelector(AnchorRegistry.BadPrev.selector, bytes32(uint256(1)), bytes32(uint256(9))));
        reg.anchor(DESK, bytes32(uint256(2)), bytes32(uint256(9)), 1, 2, 2);
    }

    function test_firstAnchorMustHaveZeroPrev() public {
        vm.prank(writer);
        vm.expectRevert(abi.encodeWithSelector(AnchorRegistry.BadPrev.selector, bytes32(0), bytes32(uint256(7))));
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(uint256(7)), 1, 1, 1);
    }

    function test_emptyAndBadRangeRejected() public {
        vm.startPrank(writer);
        vm.expectRevert(AnchorRegistry.EmptyBatch.selector);
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 0, 1, 1);
        vm.expectRevert(AnchorRegistry.EmptyBatch.selector);
        reg.anchor(DESK, bytes32(0), bytes32(0), 1, 1, 1);
        vm.expectRevert(AnchorRegistry.BadRange.selector);
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 1, 5, 4);
        vm.stopPrank();
    }

    function test_onlyOwnerManagesWriters() public {
        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSignature("OwnableUnauthorizedAccount(address)", stranger));
        reg.setWriter(stranger, true);
        reg.setWriter(stranger, true);
        assertTrue(reg.isWriter(stranger));
        reg.setWriter(writer, false);
        vm.prank(writer);
        vm.expectRevert(AnchorRegistry.NotWriter.selector);
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 1, 1, 1);
    }

    function test_streamsAreIndependent() public {
        vm.startPrank(writer);
        reg.anchor(DESK, bytes32(uint256(1)), bytes32(0), 1, 1, 1);
        reg.anchor(keccak256("rail"), bytes32(uint256(5)), bytes32(0), 1, 1, 1);
        vm.stopPrank();
        assertEq(reg.seqOf(DESK), 1);
        assertEq(reg.seqOf(keccak256("rail")), 1);
    }
}

/// Security review 2026-10 (SECURITY-REVIEW.md, finding AR-01/AR-02 and coverage gaps).
contract AnchorRegistryOwnershipTest is Test {
    AnchorRegistry reg;
    address writer = address(0xA11CE);
    address stranger = address(0xBAD);
    address newOwner = address(0xB0B);

    function setUp() public {
        reg = new AnchorRegistry(writer);
    }

    /// AR-01: a mistyped transferOwnership must not hand the registry to an address nobody controls.
    function test_ownershipTransferIsTwoStep() public {
        reg.transferOwnership(newOwner);
        assertEq(reg.owner(), address(this), "owner must not change before acceptance");
        assertEq(reg.pendingOwner(), newOwner);

        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSignature("OwnableUnauthorizedAccount(address)", stranger));
        reg.acceptOwnership();

        vm.prank(newOwner);
        reg.acceptOwnership();
        assertEq(reg.owner(), newOwner);
        assertEq(reg.pendingOwner(), address(0));

        // old owner has lost writer management
        vm.expectRevert(abi.encodeWithSignature("OwnableUnauthorizedAccount(address)", address(this)));
        reg.setWriter(stranger, true);
    }

    function test_strangerCannotTransferOwnership() public {
        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSignature("OwnableUnauthorizedAccount(address)", stranger));
        reg.transferOwnership(stranger);
    }

    /// AR-02: renouncing would freeze the writer set forever (a leaked writer key could never be revoked).
    function test_renounceOwnershipIsDisabled() public {
        vm.expectRevert(AnchorRegistry.RenounceDisabled.selector);
        reg.renounceOwnership();
        assertEq(reg.owner(), address(this));
    }

    function test_setWriterRejectsZeroAddress() public {
        vm.expectRevert(AnchorRegistry.ZeroAddress.selector);
        reg.setWriter(address(0), true);
    }

    function test_constructorWithoutWriter() public {
        AnchorRegistry r = new AnchorRegistry(address(0));
        assertFalse(r.isWriter(address(0)));
        assertEq(r.owner(), address(this));
        vm.prank(writer);
        vm.expectRevert(AnchorRegistry.NotWriter.selector);
        r.anchor(keccak256("desk"), bytes32(uint256(1)), bytes32(0), 1, 1, 1);
    }

    function test_unknownSeqReturnsEmptyAnchor() public view {
        AnchorRegistry.Anchor memory a = reg.getAnchor(keccak256("desk"), 1);
        assertEq(a.root, bytes32(0));
        assertEq(reg.latestRoot(keccak256("desk")), bytes32(0));
    }
}

/// Property: every stored anchor names the root of the one before it (hash chain is unbroken),
/// and nothing but the latest root is accepted as prevRoot.
contract AnchorRegistryChainFuzzTest is Test {
    AnchorRegistry reg;
    address writer = address(0xA11CE);
    bytes32 constant S = keccak256("rail");

    function setUp() public {
        reg = new AnchorRegistry(writer);
    }

    function testFuzz_chainStaysLinked(bytes32 seed, uint8 n, bytes32 wrongPrev) public {
        n = uint8(bound(n, 1, 40));
        bytes32 prev;
        vm.startPrank(writer);
        for (uint256 i = 0; i < n; i++) {
            bytes32 root = keccak256(abi.encode(seed, i));
            if (wrongPrev != prev) {
                vm.expectRevert(abi.encodeWithSelector(AnchorRegistry.BadPrev.selector, prev, wrongPrev));
                reg.anchor(S, root, wrongPrev, 1, uint64(i), uint64(i));
            }
            reg.anchor(S, root, prev, 1, uint64(i), uint64(i));
            prev = root;
        }
        vm.stopPrank();
        assertEq(reg.seqOf(S), n);
        assertEq(reg.latestRoot(S), prev);
        for (uint256 s = 2; s <= n; s++) {
            assertEq(reg.getAnchor(S, s).prevRoot, reg.getAnchor(S, s - 1).root);
        }
        assertEq(reg.getAnchor(S, 1).prevRoot, bytes32(0));
    }
}
