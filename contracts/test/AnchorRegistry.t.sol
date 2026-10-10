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
        vm.expectRevert(AnchorRegistry.NotOwner.selector);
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
