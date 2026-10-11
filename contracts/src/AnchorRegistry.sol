// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.24;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {Ownable2Step} from "@openzeppelin/contracts/access/Ownable2Step.sol";

/// @title AnchorRegistry — UnyKorn Chain's record of what UnyKorn does.
/// @author UnyKorn LLC
/// @notice Each anchor is the Merkle root of a batch of SHA-256 fingerprints (no personal data on chain).
///         Anchors form one hash chain per stream: every anchor names the previous root, so a batch
///         cannot be dropped or rewritten without breaking the chain.
///         Ownership is two-step (OpenZeppelin Ownable2Step) and cannot be renounced, so the writer set
///         can always be corrected by a live owner.
contract AnchorRegistry is Ownable2Step {
    struct Anchor {
        bytes32 root;      // Merkle root of the batch's leaf fingerprints
        bytes32 prevRoot;  // root of the previous anchor in this stream (0 for the first)
        uint64 count;      // number of records in the batch
        uint64 firstRef;   // source cursor range covered (e.g. first/last row id)
        uint64 lastRef;
        uint64 at;         // block timestamp
    }

    /// @notice Addresses allowed to append anchors (to any stream).
    mapping(address => bool) public isWriter;
    /// @notice Number of anchors written to a stream; also the seq of its latest anchor.
    mapping(bytes32 => uint256) public seqOf;
    /// @dev stream => seq (1-based) => anchor
    mapping(bytes32 => mapping(uint256 => Anchor)) private _anchors;

    /// @notice A batch root was appended to a stream.
    /// @param stream   keccak256 of the stream name
    /// @param seq      1-based position of this anchor in the stream
    /// @param root     Merkle root of the batch
    /// @param prevRoot root of the previous anchor (0 for the first)
    /// @param count    number of records in the batch
    /// @param firstRef first source cursor covered
    /// @param lastRef  last source cursor covered
    event Anchored(bytes32 indexed stream, uint256 indexed seq, bytes32 root, bytes32 prevRoot, uint64 count, uint64 firstRef, uint64 lastRef);
    /// @notice A writer was added or removed.
    /// @param writer  the address
    /// @param allowed true if it may now write
    event WriterSet(address indexed writer, bool allowed);

    error NotWriter();
    error BadPrev(bytes32 expected, bytes32 given);
    error EmptyBatch();
    error BadRange();
    error ZeroAddress();
    error RenounceDisabled();

    /// @notice Deploy; the deployer becomes owner.
    /// @param writer optional first writer (address(0) for none)
    constructor(address writer) Ownable(msg.sender) {
        if (writer != address(0)) {
            isWriter[writer] = true;
            emit WriterSet(writer, true);
        }
    }

    /// @notice Add or remove a writer. Owner only.
    /// @param writer  the address (non-zero)
    /// @param allowed true to allow, false to revoke
    function setWriter(address writer, bool allowed) external onlyOwner {
        if (writer == address(0)) revert ZeroAddress();
        isWriter[writer] = allowed;
        emit WriterSet(writer, allowed);
    }

    /// @notice Disabled: with no owner the writer set could never be changed again.
    function renounceOwnership() public view override onlyOwner {
        revert RenounceDisabled();
    }

    /// @notice Append a batch root to a stream. Writer only.
    /// @param stream   keccak256 of the stream name, e.g. keccak256("desk")
    /// @param root     Merkle root of the batch (non-zero)
    /// @param prevRoot must equal this stream's latest root (0 for the first anchor)
    /// @param count    number of records in the batch (non-zero)
    /// @param firstRef first source cursor covered
    /// @param lastRef  last source cursor covered (>= firstRef)
    /// @return seq     1-based position of the new anchor
    function anchor(bytes32 stream, bytes32 root, bytes32 prevRoot, uint64 count, uint64 firstRef, uint64 lastRef) external returns (uint256 seq) {
        if (!isWriter[msg.sender]) revert NotWriter();
        if (count == 0 || root == bytes32(0)) revert EmptyBatch();
        if (lastRef < firstRef) revert BadRange();
        uint256 n = seqOf[stream];
        bytes32 latest = n == 0 ? bytes32(0) : _anchors[stream][n].root;
        if (prevRoot != latest) revert BadPrev(latest, prevRoot);
        seq = n + 1;
        _anchors[stream][seq] = Anchor(root, prevRoot, count, firstRef, lastRef, uint64(block.timestamp));
        seqOf[stream] = seq;
        emit Anchored(stream, seq, root, prevRoot, count, firstRef, lastRef);
    }

    /// @notice Read one anchor. Returns an all-zero struct when seq is 0 or beyond seqOf(stream);
    ///         callers must check seqOf first and treat root == 0 as "no such anchor".
    /// @param stream keccak256 of the stream name
    /// @param seq    1-based position
    /// @return the stored anchor
    function getAnchor(bytes32 stream, uint256 seq) external view returns (Anchor memory) {
        return _anchors[stream][seq];
    }

    /// @notice Latest root of a stream (0 if the stream is empty).
    /// @param stream keccak256 of the stream name
    /// @return the latest root
    function latestRoot(bytes32 stream) external view returns (bytes32) {
        uint256 n = seqOf[stream];
        return n == 0 ? bytes32(0) : _anchors[stream][n].root;
    }
}
