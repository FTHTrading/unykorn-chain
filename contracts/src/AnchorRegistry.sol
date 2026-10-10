// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.24;

/// @title AnchorRegistry — UnyKorn Chain's record of what UnyKorn does.
/// @notice Each anchor is the Merkle root of a batch of SHA-256 fingerprints (no personal data on chain).
///         Anchors form one hash chain per stream: every anchor names the previous root, so a batch
///         cannot be dropped or rewritten without breaking the chain.
contract AnchorRegistry {
    struct Anchor {
        bytes32 root;      // Merkle root of the batch's leaf fingerprints
        bytes32 prevRoot;  // root of the previous anchor in this stream (0 for the first)
        uint64 count;      // number of records in the batch
        uint64 firstRef;   // source cursor range covered (e.g. first/last row id)
        uint64 lastRef;
        uint64 at;         // block timestamp
    }

    address public owner;
    mapping(address => bool) public isWriter;
    mapping(bytes32 => uint256) public seqOf;                       // stream => number of anchors
    mapping(bytes32 => mapping(uint256 => Anchor)) private _anchors; // stream => seq (1-based) => anchor

    event Anchored(bytes32 indexed stream, uint256 indexed seq, bytes32 root, bytes32 prevRoot, uint64 count, uint64 firstRef, uint64 lastRef);
    event WriterSet(address indexed writer, bool allowed);
    event OwnerChanged(address indexed previousOwner, address indexed newOwner);

    error NotOwner();
    error NotWriter();
    error BadPrev(bytes32 expected, bytes32 given);
    error EmptyBatch();
    error BadRange();
    error ZeroAddress();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    constructor(address writer) {
        owner = msg.sender;
        emit OwnerChanged(address(0), msg.sender);
        if (writer != address(0)) {
            isWriter[writer] = true;
            emit WriterSet(writer, true);
        }
    }

    function setWriter(address writer, bool allowed) external onlyOwner {
        if (writer == address(0)) revert ZeroAddress();
        isWriter[writer] = allowed;
        emit WriterSet(writer, allowed);
    }

    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        emit OwnerChanged(owner, newOwner);
        owner = newOwner;
    }

    /// @param stream   keccak256 of the stream name, e.g. keccak256("desk")
    /// @param prevRoot must equal this stream's latest root (0 for the first anchor)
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

    function getAnchor(bytes32 stream, uint256 seq) external view returns (Anchor memory) {
        return _anchors[stream][seq];
    }

    function latestRoot(bytes32 stream) external view returns (bytes32) {
        uint256 n = seqOf[stream];
        return n == 0 ? bytes32(0) : _anchors[stream][n].root;
    }
}
