// SPDX-License-Identifier: MIT
pragma solidity 0.8.20;

/**
 * @title WeldComplianceASC (v1.1.0)
 * @notice Adaptive Smart Contract: regulatory enforcement kernel of the
 *         Adaptive Trust Chain (ATC) framework for green hydrogen infrastructure.
 *
 * @dev Implements the revised Algorithm 1 of the Frontiers in Blockchain manuscript
 *      "Adaptive Trust Chain (ATC): A Blockchain-Based Weld Certification Framework for
 *      Structural Integrity Assurance in Green Hydrogen Infrastructure".
 *
 *      Changes relative to v1.0.0 (all prompted by testing and review):
 *      - Equipment calibration is stored as an expiry timestamp and evaluated against
 *        block.timestamp; v1.0.0 stored a boolean flag that nothing expired.
 *      - Thresholds are stored per welding procedure specification (wpsID) and are
 *        changed only through a multi-signature proposal that carries the full threshold set.
 *      - Welders are identified by welderRef = keccak256(DID || salt), computed off-chain.
 *        The DID itself never enters calldata or storage. The DID-to-person mapping is off-chain.
 *      - checkCompliance additionally checks six-monthly confirmation and the
 *        qualification scope of the welder for the procedure.
 *      - recordWeld is callable only by an authorized gateway identity and re-evaluates
 *        compliance on-chain. v1.0.0 stored a caller-supplied flag and always emitted the
 *        PREHEAT reason code on denial.
 *      - Certificate validity cap is three years (+30 days) to admit both ISO 9606-1
 *        revalidation routes (two or three years).
 *      - attachNDT records whether the result passed. A rejected result keeps the weld
 *        unfinalized; a repair is recorded as a new weld with parentWeldID.
 *      - Ownership is transferable in two steps. In deployment the owner must be a
 *        council-controlled multisig; the contract cannot enforce this.
 *
 *      Known limits: compliance at recordWeld time uses ledger state at that time, so a
 *      credential that lapses between weld start and recording is recorded as non-compliant.
 *      Time comes from block.timestamp, which can lag real time on a QBFT network.
 */
contract WeldComplianceASC {

    // ───────────────────────── Events ─────────────────────────

    event WeldRecorded(
        bytes32 indexed weldID,
        bytes32 indexed welderRef,
        bytes32 equipmentID,
        bytes32 wpsID,
        bool    compliant,
        bytes32 reason,
        uint256 timestamp
    );
    event NDTLinked(bytes32 indexed weldID, bytes32 ndtHash, bool passed, string ipfsCid);
    event ThresholdsUpdated(bytes32 indexed wpsID, address updatedBy, uint256 timestamp);
    event CredentialRegistered(bytes32 indexed welderRef, uint256 expiry, address registrar);
    event CredentialConfirmed(bytes32 indexed welderRef, uint256 confirmedAt, address registrar);
    event CalibrationSet(bytes32 indexed equipmentID, uint256 expiry);
    event ScopeSet(bytes32 indexed welderRef, bytes32 indexed wpsID, bool covered);
    event GovernanceProposalSubmitted(bytes32 indexed proposalID, bytes32 indexed wpsID, address proposer);
    event GovernanceProposalExecuted(bytes32 indexed proposalID, uint256 signatoryCount);
    event OwnershipTransferStarted(address indexed previousOwner, address indexed newOwner);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);

    // ───────────────────────── Reason codes ─────────────────────────

    bytes32 public constant REASON_COMPLIANT      = "COMPLIANT";
    bytes32 public constant REASON_WPS_UNKNOWN    = "WPS_UNKNOWN";
    bytes32 public constant REASON_CERT_NOT_FOUND = "CERT_NOT_FOUND";
    bytes32 public constant REASON_CERT_EXPIRED   = "CERT_EXPIRED";
    bytes32 public constant REASON_CONFIRMATION   = "CONFIRMATION_LAPSED";
    bytes32 public constant REASON_SCOPE          = "SCOPE_NOT_QUALIFIED";
    bytes32 public constant REASON_CALIBRATION    = "CALIBRATION_EXPIRED";
    bytes32 public constant REASON_PREHEAT        = "PREHEAT_BELOW_MIN";
    bytes32 public constant REASON_INTERPASS      = "INTERPASS_ABOVE_MAX";
    bytes32 public constant REASON_HUMIDITY       = "HUMIDITY_HIGH";

    // ───────────────────────── Constants ─────────────────────────

    uint256 public constant MIN_SIGNATORIES       = 3;
    uint256 public constant CONFIRMATION_INTERVAL = 180 days;            // six-monthly confirmation
    uint256 public constant MAX_VALIDITY          = 3 * 365 days + 30 days; // longest revalidation route

    // ───────────────────────── Data ─────────────────────────

    struct ComplianceThresholds {
        uint256 minPreheatTemp;   // °C x 10
        uint256 maxInterpassTemp; // °C x 10
        uint256 minHumidity;      // % RH x 10 (retained for governance, not evaluated)
        uint256 maxHumidity;      // % RH x 10
        uint256 minNDTCoverage;   // % x 10 (retained for governance, not evaluated)
        bool    defined;
    }

    struct Welder {
        uint256 expiry;
        uint256 lastConfirmation;
    }

    struct StructuralPassport {
        bytes32 welderRef;
        bytes32 equipmentID;
        bytes32 wpsID;
        bytes32 parentWeldID;   // non-zero for a repair or re-inspection record
        uint256 preheatTemp;
        uint256 interpassTemp;
        uint256 humidity;
        bytes32 batchID;
        bytes32 ndtHash;
        string  ipfsCid;
        bool    ndtAttached;
        bool    ndtPassed;
        uint256 timestamp;
        uint256 sequenceNo;
        bool    compliant;
        bytes32 reason;
    }

    struct GovernanceProposal {
        bytes32 wpsID;
        ComplianceThresholds proposed;
        uint256 signatureCount;
        bool    exists;
        bool    executed;
        mapping(address => bool) signed;
    }

    mapping(bytes32 => ComplianceThresholds) public thresholds;           // wpsID => thresholds
    mapping(bytes32 => Welder)               public welderRegistry;       // welderRef => credential
    mapping(bytes32 => mapping(bytes32 => bool)) public qualificationScope; // welderRef => wpsID => covered
    mapping(bytes32 => uint256)              public calibrationExpiry;    // equipmentID => calibration expiry (0 = none)
    mapping(bytes32 => uint256)              public weldSequence;         // equipmentID => counter
    mapping(bytes32 => StructuralPassport)   private _passports;
    mapping(bytes32 => GovernanceProposal)   private _proposals;

    mapping(address => bool) public governanceCouncil;
    mapping(address => bool) public credentialRegistrars;
    mapping(address => bool) public ndtCertifiers;
    mapping(address => bool) public gateways;

    address public owner;
    address public pendingOwner;

    // ───────────────────────── Constructor ─────────────────────────

    constructor(
        bytes32 _wpsID,
        uint256 _minPreheat,
        uint256 _maxInterpass,
        uint256 _minHumidity,
        uint256 _maxHumidity,
        uint256 _minNDT
    ) {
        owner = msg.sender;
        governanceCouncil[msg.sender]    = true;
        credentialRegistrars[msg.sender] = true;
        ndtCertifiers[msg.sender]        = true;
        thresholds[_wpsID] = ComplianceThresholds(_minPreheat, _maxInterpass, _minHumidity, _maxHumidity, _minNDT, true);
    }

    // ───────────────────────── Modifiers ─────────────────────────

    modifier onlyOwner()     { require(msg.sender == owner, "ATC: not owner"); _; }
    modifier onlyCouncil()   { require(governanceCouncil[msg.sender], "ATC: not governance council"); _; }
    modifier onlyRegistrar() { require(credentialRegistrars[msg.sender], "ATC: not registrar"); _; }
    modifier onlyCertifier() { require(ndtCertifiers[msg.sender], "ATC: not NDT certifier"); _; }
    modifier onlyGateway()   { require(gateways[msg.sender], "ATC: not gateway"); _; }

    // ───────────────────────── Algorithm 1: compliance ─────────────────────────

    function _evaluate(
        bytes32 welderRef,
        bytes32 equipmentID,
        bytes32 wpsID,
        uint256 preheatTemp,
        uint256 interpassT,
        uint256 humidity
    ) internal view returns (bool, bytes32) {
        ComplianceThresholds storage t = thresholds[wpsID];
        if (!t.defined) return (false, REASON_WPS_UNKNOWN);

        Welder storage w = welderRegistry[welderRef];
        if (w.expiry == 0)                                         return (false, REASON_CERT_NOT_FOUND);
        if (block.timestamp > w.expiry)                            return (false, REASON_CERT_EXPIRED);
        if (block.timestamp > w.lastConfirmation + CONFIRMATION_INTERVAL) return (false, REASON_CONFIRMATION);
        if (!qualificationScope[welderRef][wpsID])                 return (false, REASON_SCOPE);

        if (block.timestamp > calibrationExpiry[equipmentID])      return (false, REASON_CALIBRATION);
        if (preheatTemp < t.minPreheatTemp)                        return (false, REASON_PREHEAT);
        if (interpassT  > t.maxInterpassTemp)                      return (false, REASON_INTERPASS);
        if (humidity    > t.maxHumidity)                           return (false, REASON_HUMIDITY);
        return (true, REASON_COMPLIANT);
    }

    /// @notice Read-only pre-weld evaluation served to the Oracle Gateway (no state change).
    function checkCompliance(
        bytes32 welderRef,
        bytes32 equipmentID,
        bytes32 wpsID,
        uint256 preheatTemp,
        uint256 interpassT,
        uint256 humidity
    ) external view returns (bool compliant, bytes32 reason) {
        return _evaluate(welderRef, equipmentID, wpsID, preheatTemp, interpassT, humidity);
    }

    /// @notice Record a completed weld. Compliance is re-evaluated here; the caller cannot supply it.
    function recordWeld(
        bytes32 welderRef,
        bytes32 equipmentID,
        bytes32 wpsID,
        uint256 preheatTemp,
        uint256 interpassT,
        uint256 humidity,
        bytes32 batchID,
        bytes32 parentWeldID
    ) external onlyGateway returns (bytes32 weldID) {
        if (parentWeldID != bytes32(0)) {
            require(_passports[parentWeldID].welderRef != bytes32(0), "ATC: parent weld not found");
        }
        (bool ok, bytes32 reason) = _evaluate(welderRef, equipmentID, wpsID, preheatTemp, interpassT, humidity);

        uint256 seq = weldSequence[equipmentID];
        weldSequence[equipmentID] = seq + 1;
        weldID = keccak256(abi.encodePacked(welderRef, equipmentID, seq));

        StructuralPassport storage sp = _passports[weldID];
        sp.welderRef     = welderRef;
        sp.equipmentID   = equipmentID;
        sp.wpsID         = wpsID;
        sp.parentWeldID  = parentWeldID;
        sp.preheatTemp   = preheatTemp;
        sp.interpassTemp = interpassT;
        sp.humidity      = humidity;
        sp.batchID       = batchID;
        sp.timestamp     = block.timestamp;
        sp.sequenceNo    = seq;
        sp.compliant     = ok;
        sp.reason        = reason;

        emit WeldRecorded(weldID, welderRef, equipmentID, wpsID, ok, reason, block.timestamp);
    }

    /// @notice Attach an NDT result once. A rejected result leaves the passport unfinalized.
    function attachNDT(bytes32 weldID, bytes32 ndtHash, bool passed, string calldata ipfsCid)
        external onlyCertifier
    {
        StructuralPassport storage sp = _passports[weldID];
        require(sp.welderRef != bytes32(0), "ATC: weld record not found");
        require(!sp.ndtAttached,            "ATC: NDT already attached");
        require(ndtHash != bytes32(0),      "ATC: ndtHash must not be zero");
        sp.ndtHash     = ndtHash;
        sp.ipfsCid     = ipfsCid;
        sp.ndtAttached = true;
        sp.ndtPassed   = passed;
        emit NDTLinked(weldID, ndtHash, passed, ipfsCid);
    }

    /// @notice A passport is finalized only for a compliant weld with a passing NDT result.
    function isFinalized(bytes32 weldID) external view returns (bool) {
        StructuralPassport storage sp = _passports[weldID];
        return sp.welderRef != bytes32(0) && sp.compliant && sp.ndtAttached && sp.ndtPassed;
    }

    function getPassport(bytes32 weldID) external view returns (StructuralPassport memory) {
        return _passports[weldID];
    }

    // ───────────────────────── Credential registry ─────────────────────────

    function registerWelder(bytes32 welderRef, uint256 expiryTs) external onlyRegistrar {
        require(expiryTs > block.timestamp, "ATC: expiry must be future");
        require(expiryTs <= block.timestamp + MAX_VALIDITY, "ATC: expiry exceeds revalidation window");
        welderRegistry[welderRef] = Welder(expiryTs, block.timestamp);
        emit CredentialRegistered(welderRef, expiryTs, msg.sender);
    }

    /// @notice Employer/examiner six-monthly confirmation. Only valid for a registered, unexpired credential.
    function confirmWelder(bytes32 welderRef) external onlyRegistrar {
        Welder storage w = welderRegistry[welderRef];
        require(w.expiry != 0 && block.timestamp <= w.expiry, "ATC: no valid credential");
        w.lastConfirmation = block.timestamp;
        emit CredentialConfirmed(welderRef, block.timestamp, msg.sender);
    }

    function setScope(bytes32 welderRef, bytes32 wpsID, bool covered) external onlyRegistrar {
        qualificationScope[welderRef][wpsID] = covered;
        emit ScopeSet(welderRef, wpsID, covered);
    }

    /// @notice Set the calibration expiry of a piece of equipment (0 revokes the calibration).
    function setCalibration(bytes32 equipmentID, uint256 expiryTs) external onlyRegistrar {
        require(expiryTs == 0 || expiryTs > block.timestamp, "ATC: expiry must be future or zero");
        calibrationExpiry[equipmentID] = expiryTs;
        emit CalibrationSet(equipmentID, expiryTs);
    }

    // ───────────────────────── Multi-signature threshold governance ─────────────────────────

    function proposeThresholds(
        bytes32 wpsID,
        uint256 minPreheat,
        uint256 maxInterpass,
        uint256 minHumidity,
        uint256 maxHumidity,
        uint256 minNDT
    ) external onlyCouncil returns (bytes32 proposalID) {
        proposalID = keccak256(abi.encodePacked(
            wpsID, minPreheat, maxInterpass, minHumidity, maxHumidity, minNDT, block.timestamp, msg.sender
        ));
        GovernanceProposal storage p = _proposals[proposalID];
        require(!p.exists, "ATC: proposal exists");
        p.exists   = true;
        p.wpsID    = wpsID;
        p.proposed = ComplianceThresholds(minPreheat, maxInterpass, minHumidity, maxHumidity, minNDT, true);
        p.signed[msg.sender] = true;
        p.signatureCount = 1;
        emit GovernanceProposalSubmitted(proposalID, wpsID, msg.sender);
    }

    function signProposal(bytes32 proposalID) external onlyCouncil {
        GovernanceProposal storage p = _proposals[proposalID];
        require(p.exists,              "ATC: unknown proposal");
        require(!p.executed,           "ATC: already executed");
        require(!p.signed[msg.sender], "ATC: already signed");
        p.signed[msg.sender] = true;
        p.signatureCount += 1;
        if (p.signatureCount >= MIN_SIGNATORIES) {
            p.executed = true;
            thresholds[p.wpsID] = p.proposed;
            emit ThresholdsUpdated(p.wpsID, msg.sender, block.timestamp);
            emit GovernanceProposalExecuted(proposalID, p.signatureCount);
        }
    }

    // ───────────────────────── Access control ─────────────────────────

    function transferOwnership(address newOwner) external onlyOwner {
        require(newOwner != address(0), "ATC: zero address");
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }

    function acceptOwnership() external {
        require(msg.sender == pendingOwner, "ATC: not pending owner");
        emit OwnershipTransferred(owner, msg.sender);
        owner = msg.sender;
        pendingOwner = address(0);
    }

    function addCertifier(address a)       external onlyOwner { ndtCertifiers[a] = true; }
    function removeCertifier(address a)    external onlyOwner { require(a != owner, "ATC: cannot remove owner"); ndtCertifiers[a] = false; }
    function addCouncilMember(address a)   external onlyOwner { governanceCouncil[a] = true; }
    function removeCouncilMember(address a) external onlyOwner { require(a != owner, "ATC: cannot remove owner"); governanceCouncil[a] = false; }
    function addRegistrar(address a)       external onlyOwner { credentialRegistrars[a] = true; }
    function removeRegistrar(address a)    external onlyOwner { credentialRegistrars[a] = false; }
    function addGateway(address a)         external onlyOwner { gateways[a] = true; }
    function removeGateway(address a)      external onlyOwner { gateways[a] = false; }

    // ───────────────────────── Views ─────────────────────────

    function isCertValid(bytes32 welderRef) external view returns (bool) {
        Welder storage w = welderRegistry[welderRef];
        return w.expiry != 0 && block.timestamp <= w.expiry
            && block.timestamp <= w.lastConfirmation + CONFIRMATION_INTERVAL;
    }
}
