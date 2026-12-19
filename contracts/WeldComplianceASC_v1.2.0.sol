// SPDX-License-Identifier: MIT
pragma solidity 0.8.20;

/**
 * @title WeldComplianceASC (contract v1.2.0)
 * @notice Reference smart contract of the Adaptive Trust Chain (ATC).
 *
 * @dev Contract versions (the label "contract vX" is separate from the archive release labels):
 *      contract v1.0.0  first public version (Zenodo 10.5281/zenodo.23107641).
 *      contract v1.1.0  per-WPS thresholds, welderRef instead of DID, confirmation and scope checks,
 *                       gateway-only recordWeld with on-chain re-evaluation, calibration expiry.
 *      contract v1.2.0  this file. Changes relative to v1.1.0, prompted by the second review round:
 *        - Records are written per pass. Each pass record names its joint (jointID) and pass number;
 *          NDT results attach to the joint, and a joint is finalized only if every pass is compliant.
 *        - recordWeld evaluates compliance at the signed issue time of the permissive that the pass
 *          followed (permitIssuedAt), not at block time, within a bounded recording window, and stores
 *          the permit hash and nonce so that each record is linked to the permission it followed.
 *          Credentials, confirmations, scope, calibration and thresholds keep enough history for the
 *          evaluation at issue time; a record whose state at issue time cannot be resolved is stored
 *          as non-compliant with reason STATE_UNRESOLVED.
 *        - A supervised manual fallback must be authorized on the ledger by two parties (the
 *          fabricator's welding coordinator and the inspection body); passes welded under it are
 *          recorded by the coordinator and marked as not ledger-verified.
 *        - Every role change, including council membership, needs an m-of-n council quorum.
 *          There is no owner key.
 */
contract WeldComplianceASC {

    // ───────────────────────── Events ─────────────────────────

    event PassRecorded(
        bytes32 indexed passID,
        bytes32 indexed jointID,
        uint256 passNo,
        bytes32 indexed welderRef,
        bytes32 permitHash,
        bool    compliant,
        bytes32 reason,
        bool    ledgerVerified
    );
    event NDTLinked(bytes32 indexed jointID, bytes32 ndtHash, bool passed, string ipfsCid);
    event ThresholdsUpdated(bytes32 indexed wpsID, uint256 version, uint256 effectiveFrom);
    event CredentialRegistered(bytes32 indexed welderRef, uint256 expiry, address registrar);
    event CredentialConfirmed(bytes32 indexed welderRef, uint256 confirmedAt, address registrar);
    event CalibrationSet(bytes32 indexed equipmentID, uint256 expiry);
    event ScopeSet(bytes32 indexed welderRef, bytes32 indexed wpsID, bool covered);
    event ProposalSubmitted(bytes32 indexed proposalID, uint8 kind, address proposer);
    event ProposalExecuted(bytes32 indexed proposalID, uint256 signatoryCount);
    event RoleChanged(uint8 indexed role, address indexed account, bool granted);
    event FallbackRequested(bytes32 indexed fallbackID, bytes32 indexed equipmentID, uint256 fromTs, uint256 untilTs, bytes32 reasonHash);
    event FallbackAuthorized(bytes32 indexed fallbackID, address inspector);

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
    bytes32 public constant REASON_UNRESOLVED     = "STATE_UNRESOLVED";
    bytes32 public constant REASON_WINDOW         = "OUTSIDE_RECORD_WINDOW";

    // ───────────────────────── Constants ─────────────────────────

    uint256 public constant MIN_SIGNATORIES       = 3;
    uint256 public constant CONFIRMATION_INTERVAL = 180 days;              // six-monthly confirmation
    uint256 public constant MAX_VALIDITY          = 3 * 365 days + 30 days; // longest revalidation route
    uint256 public constant MAX_RECORD_DELAY      = 12 hours;   // permit issue -> record inclusion
    uint256 public constant MAX_CLOCK_AHEAD       = 60;         // s; Gateway clock ahead of block time
    uint256 public constant MAX_FALLBACK          = 24 hours;   // longest single fallback window

    uint8 public constant ROLE_COUNCIL     = 1;
    uint8 public constant ROLE_REGISTRAR   = 2;
    uint8 public constant ROLE_CERTIFIER   = 3;   // NDT / inspection body
    uint8 public constant ROLE_GATEWAY     = 4;
    uint8 public constant ROLE_COORDINATOR = 5;   // fabricator's responsible welding coordinator

    uint8 public constant KIND_THRESHOLDS  = 1;
    uint8 public constant KIND_ROLE        = 2;

    // ───────────────────────── Data ─────────────────────────

    struct ComplianceThresholds {
        uint256 minPreheatTemp;   // °C x 10; also the minimum temperature at the start of every pass
        uint256 maxInterpassTemp; // °C x 10
        uint256 minHumidity;      // % RH x 10 (retained for governance, not evaluated)
        uint256 maxHumidity;      // % RH x 10
        uint256 minNDTCoverage;   // % x 10 (retained for governance, not evaluated)
    }
    struct ThresholdVersion { uint64 effectiveFrom; ComplianceThresholds t; }

    /// One level of history per object is kept so that state can be evaluated at a past issue time.
    struct Welder {
        uint64 expiry;       uint64 registeredAt;
        uint64 prevExpiry;   uint64 prevRegisteredAt;
        uint64 lastConfirmation; uint64 prevConfirmation;
    }
    struct Scope       { bool covered; bool prevCovered; uint64 changedAt; uint64 prevChangedAt; }
    struct Calibration { uint64 expiry; uint64 setAt; uint64 prevExpiry; uint64 prevSetAt; }

    /// Input of one pass record. Temperatures are those measured at the start of the pass:
    /// minStartTemp is checked against the minimum preheat (pass 1) or minimum interpass
    /// temperature, maxStartTemp against the maximum interpass temperature.
    struct PassInput {
        bytes32 jointID;
        uint256 passNo;          // 1, 2, 3, ... in order
        bytes32 welderRef;
        bytes32 equipmentID;
        bytes32 wpsID;
        uint256 minStartTemp;
        uint256 maxStartTemp;
        uint256 humidity;
        bytes32 batchID;
        bytes32 parentJointID;   // non-zero for a repair of an earlier joint
        bytes32 permitHash;      // hash of the signed permissive payload the pass followed
        uint256 permitNonce;
        uint256 permitIssuedAt;  // signed issue time of that payload (Gateway clock, s)
    }

    struct PassRecord {
        bytes32 jointID; uint256 passNo; bytes32 welderRef; bytes32 equipmentID; bytes32 wpsID;
        uint256 minStartTemp; uint256 maxStartTemp; uint256 humidity; bytes32 batchID;
        bytes32 permitHash; uint256 permitNonce; uint256 evaluatedAt; uint256 recordedAt;
        bool compliant; bytes32 reason; bool ledgerVerified; bytes32 fallbackID;
    }

    struct Joint {
        bytes32 wpsID; bytes32 parentJointID; uint256 passCount; uint256 nonCompliantPasses;
        uint256 fallbackPasses; bytes32 ndtHash; string ipfsCid; bool ndtAttached; bool ndtPassed;
    }

    struct Fallback {
        bytes32 equipmentID; uint64 fromTs; uint64 untilTs; bytes32 reasonHash;
        address coordinator; address inspector; bool authorized;
    }

    struct Proposal {
        uint8 kind; bytes32 wpsID; ComplianceThresholds proposed;
        uint8 role; address account; bool grant;
        uint256 signatureCount; bool exists; bool executed;
        mapping(address => bool) signed;
    }

    mapping(bytes32 => ThresholdVersion[])        private _thresholds;   // wpsID => versions
    mapping(bytes32 => Welder)                    public  welderRegistry;
    mapping(bytes32 => mapping(bytes32 => Scope)) public  qualificationScope;
    mapping(bytes32 => Calibration)               public  calibration;
    mapping(bytes32 => PassRecord)                private _passes;      // passID => record
    mapping(bytes32 => Joint)                     private _joints;
    mapping(bytes32 => bool)                      public  permitUsed;
    mapping(bytes32 => Fallback)                  public  fallbacks;
    mapping(bytes32 => Proposal)                  private _proposals;
    mapping(uint8 => mapping(address => bool))    public  hasRole;
    uint256 public councilSize;
    uint256 private _nonce;

    // ───────────────────────── Constructor ─────────────────────────

    constructor(
        address[] memory council,
        address[] memory registrars,
        address[] memory certifiers,
        address[] memory gateways_,
        address[] memory coordinators,
        bytes32 wpsID,
        ComplianceThresholds memory initial
    ) {
        for (uint256 i = 0; i < council.length; i++) _setRole(ROLE_COUNCIL, council[i], true);
        require(councilSize >= MIN_SIGNATORIES, "ATC: council below quorum");
        for (uint256 i = 0; i < registrars.length; i++)   _setRole(ROLE_REGISTRAR, registrars[i], true);
        for (uint256 i = 0; i < certifiers.length; i++)   _setRole(ROLE_CERTIFIER, certifiers[i], true);
        for (uint256 i = 0; i < gateways_.length; i++)    _setRole(ROLE_GATEWAY, gateways_[i], true);
        for (uint256 i = 0; i < coordinators.length; i++) _setRole(ROLE_COORDINATOR, coordinators[i], true);
        _thresholds[wpsID].push(ThresholdVersion(uint64(block.timestamp), initial));
        emit ThresholdsUpdated(wpsID, 1, block.timestamp);
    }

    modifier only(uint8 role) { require(hasRole[role][msg.sender], "ATC: missing role"); _; }

    // ───────────────────────── State at a given time ─────────────────────────

    function _thresholdsAt(bytes32 wpsID, uint256 at) internal view returns (bool, ComplianceThresholds memory t) {
        ThresholdVersion[] storage v = _thresholds[wpsID];
        for (uint256 i = v.length; i > 0; i--) {
            if (v[i - 1].effectiveFrom <= at) return (true, v[i - 1].t);
        }
        return (false, t);
    }

    /// Returns (resolved, expiry, confirmation) of a credential as it stood at time `at`.
    function _welderAt(bytes32 ref, uint256 at) internal view returns (bool, uint256, uint256) {
        Welder storage w = welderRegistry[ref];
        uint256 exp;
        if (w.registeredAt <= at)          exp = w.expiry;
        else if (w.prevRegisteredAt <= at) exp = w.prevExpiry;      // 0 if never registered before
        else return (false, 0, 0);
        uint256 conf;
        if (w.lastConfirmation <= at)      conf = w.lastConfirmation;
        else if (w.prevConfirmation <= at) conf = w.prevConfirmation;
        else return (false, 0, 0);
        return (true, exp, conf);
    }

    function _scopeAt(bytes32 ref, bytes32 wpsID, uint256 at) internal view returns (bool, bool) {
        Scope storage s = qualificationScope[ref][wpsID];
        if (s.changedAt <= at)     return (true, s.covered);
        if (s.prevChangedAt <= at) return (true, s.prevCovered);
        return (false, false);
    }

    function _calibrationAt(bytes32 eq, uint256 at) internal view returns (bool, uint256) {
        Calibration storage c = calibration[eq];
        if (c.setAt <= at)     return (true, c.expiry);
        if (c.prevSetAt <= at) return (true, c.prevExpiry);
        return (false, 0);
    }

    // ───────────────────────── Algorithm 1: compliance ─────────────────────────

    function _credentialsAt(bytes32 welderRef, bytes32 equipmentID, bytes32 wpsID, uint256 at)
        internal view returns (bool, bytes32)
    {
        (bool r1, uint256 exp, uint256 conf) = _welderAt(welderRef, at);
        if (!r1)                                   return (false, REASON_UNRESOLVED);
        if (exp == 0)                              return (false, REASON_CERT_NOT_FOUND);
        if (at > exp)                              return (false, REASON_CERT_EXPIRED);
        if (at > conf + CONFIRMATION_INTERVAL)     return (false, REASON_CONFIRMATION);
        (bool r2, bool covered) = _scopeAt(welderRef, wpsID, at);
        if (!r2)                                   return (false, REASON_UNRESOLVED);
        if (!covered)                              return (false, REASON_SCOPE);
        (bool r3, uint256 calExp) = _calibrationAt(equipmentID, at);
        if (!r3)                                   return (false, REASON_UNRESOLVED);
        if (at > calExp)                           return (false, REASON_CALIBRATION);
        return (true, REASON_COMPLIANT);
    }

    function _evaluateAt(
        bytes32 welderRef, bytes32 equipmentID, bytes32 wpsID,
        uint256 minStartTemp, uint256 maxStartTemp, uint256 humidity, uint256 at
    ) internal view returns (bool, bytes32) {
        (bool known, ComplianceThresholds memory t) = _thresholdsAt(wpsID, at);
        if (!known) return (false, REASON_WPS_UNKNOWN);
        (bool okc, bytes32 rc) = _credentialsAt(welderRef, equipmentID, wpsID, at);
        if (!okc) return (false, rc);
        if (minStartTemp < t.minPreheatTemp)       return (false, REASON_PREHEAT);
        if (maxStartTemp > t.maxInterpassTemp)     return (false, REASON_INTERPASS);
        if (humidity     > t.maxHumidity)          return (false, REASON_HUMIDITY);
        return (true, REASON_COMPLIANT);
    }

    /// @notice Read-only evaluation served to the Oracle Gateway before a pass start (no state change).
    function checkCompliance(
        bytes32 welderRef, bytes32 equipmentID, bytes32 wpsID,
        uint256 minStartTemp, uint256 maxStartTemp, uint256 humidity
    ) external view returns (bool compliant, bytes32 reason) {
        return _evaluateAt(welderRef, equipmentID, wpsID, minStartTemp, maxStartTemp, humidity, block.timestamp);
    }

    // ───────────────────────── Pass records ─────────────────────────

    function _store(PassInput calldata p, bool ok, bytes32 reason, uint256 at, bool verified, bytes32 fbID)
        internal returns (bytes32 passID)
    {
        Joint storage j = _joints[p.jointID];
        if (j.passCount == 0) {
            require(p.passNo == 1, "ATC: first pass must be pass 1");
            if (p.parentJointID != bytes32(0)) {
                require(_joints[p.parentJointID].passCount > 0, "ATC: parent joint not found");
            }
            j.wpsID = p.wpsID;
            j.parentJointID = p.parentJointID;
        } else {
            require(p.passNo == j.passCount + 1, "ATC: pass out of order");
            require(p.wpsID == j.wpsID, "ATC: WPS differs within joint");
            require(!j.ndtAttached, "ATC: joint already inspected");
        }
        j.passCount = p.passNo;
        if (!ok) j.nonCompliantPasses += 1;
        if (!verified) j.fallbackPasses += 1;

        passID = keccak256(abi.encodePacked(p.jointID, p.passNo));
        PassRecord storage r = _passes[passID];
        r.jointID = p.jointID;       r.passNo = p.passNo;          r.welderRef = p.welderRef;
        r.equipmentID = p.equipmentID; r.wpsID = p.wpsID;          r.minStartTemp = p.minStartTemp;
        r.maxStartTemp = p.maxStartTemp; r.humidity = p.humidity;  r.batchID = p.batchID;
        r.permitHash = p.permitHash; r.permitNonce = p.permitNonce; r.evaluatedAt = at;
        r.recordedAt = block.timestamp; r.compliant = ok;          r.reason = reason;
        r.ledgerVerified = verified; r.fallbackID = fbID;
        emit PassRecorded(passID, p.jointID, p.passNo, p.welderRef, p.permitHash, ok, reason, verified);
    }

    /// @notice Record a pass welded under a ledger-sourced permissive. Compliance is re-evaluated
    ///         on-chain at the permit's signed issue time; the caller cannot supply the outcome.
    function recordWeld(PassInput calldata p) external only(ROLE_GATEWAY) returns (bytes32) {
        require(p.permitHash != bytes32(0), "ATC: permit hash required");
        require(!permitUsed[p.permitHash], "ATC: permit already used");
        permitUsed[p.permitHash] = true;
        bool ok; bytes32 reason; uint256 at;
        if (p.permitIssuedAt <= block.timestamp + MAX_CLOCK_AHEAD
            && block.timestamp <= p.permitIssuedAt + MAX_RECORD_DELAY) {
            at = p.permitIssuedAt > block.timestamp ? block.timestamp : p.permitIssuedAt;
            (ok, reason) = _evaluateAt(p.welderRef, p.equipmentID, p.wpsID, p.minStartTemp, p.maxStartTemp, p.humidity, at);
        } else {
            at = block.timestamp; ok = false; reason = REASON_WINDOW;   // kept as evidence, never compliant
        }
        return _store(p, ok, reason, at, true, bytes32(0));
    }

    // ───────────────────────── Supervised manual fallback ─────────────────────────

    /// @notice The fabricator's welding coordinator requests a fallback window for one station.
    function requestFallback(bytes32 equipmentID, uint256 fromTs, uint256 untilTs, bytes32 reasonHash)
        external only(ROLE_COORDINATOR) returns (bytes32 id)
    {
        require(untilTs > fromTs && untilTs - fromTs <= MAX_FALLBACK, "ATC: invalid window");
        id = keccak256(abi.encodePacked(equipmentID, fromTs, untilTs, msg.sender, _nonce++));
        fallbacks[id] = Fallback(equipmentID, uint64(fromTs), uint64(untilTs), reasonHash, msg.sender, address(0), false);
        emit FallbackRequested(id, equipmentID, fromTs, untilTs, reasonHash);
    }

    /// @notice The inspection body (a party other than the coordinator) countersigns the window.
    function authorizeFallback(bytes32 id) external only(ROLE_CERTIFIER) {
        Fallback storage f = fallbacks[id];
        require(f.coordinator != address(0), "ATC: unknown fallback");
        require(msg.sender != f.coordinator, "ATC: second party required");
        f.inspector = msg.sender; f.authorized = true;
        emit FallbackAuthorized(id, msg.sender);
    }

    /// @notice Record a pass welded under an authorized fallback window. Written by the coordinator,
    ///         evaluated at the declared pass start, and marked as not ledger-verified.
    function recordFallbackPass(PassInput calldata p, bytes32 fallbackID)
        external only(ROLE_COORDINATOR) returns (bytes32)
    {
        Fallback storage f = fallbacks[fallbackID];
        require(f.authorized, "ATC: fallback not authorized");
        require(f.equipmentID == p.equipmentID, "ATC: other station");
        require(p.permitIssuedAt >= f.fromTs && p.permitIssuedAt <= f.untilTs, "ATC: outside fallback window");
        require(p.permitIssuedAt <= block.timestamp, "ATC: future pass start");
        (bool ok, bytes32 reason) = _evaluateAt(p.welderRef, p.equipmentID, p.wpsID, p.minStartTemp, p.maxStartTemp, p.humidity, p.permitIssuedAt);
        return _store(p, ok, reason, p.permitIssuedAt, false, fallbackID);
    }

    // ───────────────────────── NDT and finalization ─────────────────────────

    function attachNDT(bytes32 jointID, bytes32 ndtHash, bool passed, string calldata ipfsCid)
        external only(ROLE_CERTIFIER)
    {
        Joint storage j = _joints[jointID];
        require(j.passCount > 0,       "ATC: joint not found");
        require(!j.ndtAttached,        "ATC: NDT already attached");
        require(ndtHash != bytes32(0), "ATC: ndtHash must not be zero");
        j.ndtHash = ndtHash; j.ipfsCid = ipfsCid; j.ndtAttached = true; j.ndtPassed = passed;
        emit NDTLinked(jointID, ndtHash, passed, ipfsCid);
    }

    /// @notice A joint is finalized only if every pass is compliant and the NDT result passed.
    ///         Passes welded under fallback count, but stay marked in their records.
    function isFinalized(bytes32 jointID) external view returns (bool) {
        Joint storage j = _joints[jointID];
        return j.passCount > 0 && j.nonCompliantPasses == 0 && j.ndtAttached && j.ndtPassed;
    }

    function getPass(bytes32 jointID, uint256 passNo) external view returns (PassRecord memory) {
        return _passes[keccak256(abi.encodePacked(jointID, passNo))];
    }
    function getJoint(bytes32 jointID) external view returns (Joint memory) { return _joints[jointID]; }
    function thresholdVersions(bytes32 wpsID) external view returns (uint256) { return _thresholds[wpsID].length; }
    function currentThresholds(bytes32 wpsID) external view returns (ComplianceThresholds memory t) {
        (, t) = _thresholdsAt(wpsID, block.timestamp);
    }

    // ───────────────────────── Credential registry ─────────────────────────

    function registerWelder(bytes32 ref, uint256 expiryTs) external only(ROLE_REGISTRAR) {
        require(expiryTs > block.timestamp, "ATC: expiry must be future");
        require(expiryTs <= block.timestamp + MAX_VALIDITY, "ATC: expiry exceeds revalidation window");
        Welder storage w = welderRegistry[ref];
        w.prevExpiry = w.expiry; w.prevRegisteredAt = w.registeredAt;
        w.expiry = uint64(expiryTs); w.registeredAt = uint64(block.timestamp);
        w.prevConfirmation = w.lastConfirmation; w.lastConfirmation = uint64(block.timestamp);
        emit CredentialRegistered(ref, expiryTs, msg.sender);
    }

    /// @notice Six-monthly confirmation. Only valid for a registered, unexpired credential.
    function confirmWelder(bytes32 ref) external only(ROLE_REGISTRAR) {
        Welder storage w = welderRegistry[ref];
        require(w.expiry != 0 && block.timestamp <= w.expiry, "ATC: no valid credential");
        w.prevConfirmation = w.lastConfirmation; w.lastConfirmation = uint64(block.timestamp);
        emit CredentialConfirmed(ref, block.timestamp, msg.sender);
    }

    function setScope(bytes32 ref, bytes32 wpsID, bool covered) external only(ROLE_REGISTRAR) {
        Scope storage s = qualificationScope[ref][wpsID];
        s.prevCovered = s.covered; s.prevChangedAt = s.changedAt;
        s.covered = covered; s.changedAt = uint64(block.timestamp);
        emit ScopeSet(ref, wpsID, covered);
    }

    /// @notice Set the calibration expiry of a station (0 revokes the calibration).
    function setCalibration(bytes32 eq, uint256 expiryTs) external only(ROLE_REGISTRAR) {
        require(expiryTs == 0 || expiryTs > block.timestamp, "ATC: expiry must be future or zero");
        Calibration storage c = calibration[eq];
        c.prevExpiry = c.expiry; c.prevSetAt = c.setAt;
        c.expiry = uint64(expiryTs); c.setAt = uint64(block.timestamp);
        emit CalibrationSet(eq, expiryTs);
    }

    // ───────────────────────── m-of-n council governance ─────────────────────────

    function proposeThresholds(bytes32 wpsID, ComplianceThresholds calldata t)
        external only(ROLE_COUNCIL) returns (bytes32 id)
    {
        id = _newProposal(KIND_THRESHOLDS);
        Proposal storage p = _proposals[id];
        p.wpsID = wpsID; p.proposed = t;
    }

    /// @notice Grant or revoke any role, including council membership, by council quorum.
    function proposeRoleChange(uint8 role, address account, bool grant)
        external only(ROLE_COUNCIL) returns (bytes32 id)
    {
        require(role >= ROLE_COUNCIL && role <= ROLE_COORDINATOR, "ATC: unknown role");
        require(account != address(0), "ATC: zero address");
        id = _newProposal(KIND_ROLE);
        Proposal storage p = _proposals[id];
        p.role = role; p.account = account; p.grant = grant;
    }

    function _newProposal(uint8 kind) internal returns (bytes32 id) {
        id = keccak256(abi.encodePacked(kind, msg.sender, block.timestamp, _nonce++));
        Proposal storage p = _proposals[id];
        p.exists = true; p.kind = kind;
        p.signed[msg.sender] = true; p.signatureCount = 1;
        emit ProposalSubmitted(id, kind, msg.sender);
    }

    function signProposal(bytes32 id) external only(ROLE_COUNCIL) {
        Proposal storage p = _proposals[id];
        require(p.exists,              "ATC: unknown proposal");
        require(!p.executed,           "ATC: already executed");
        require(!p.signed[msg.sender], "ATC: already signed");
        p.signed[msg.sender] = true;
        p.signatureCount += 1;
        if (p.signatureCount >= MIN_SIGNATORIES) {
            p.executed = true;
            if (p.kind == KIND_THRESHOLDS) {
                _thresholds[p.wpsID].push(ThresholdVersion(uint64(block.timestamp), p.proposed));
                emit ThresholdsUpdated(p.wpsID, _thresholds[p.wpsID].length, block.timestamp);
            } else {
                _setRole(p.role, p.account, p.grant);
                require(councilSize >= MIN_SIGNATORIES, "ATC: council below quorum");
            }
            emit ProposalExecuted(id, p.signatureCount);
        }
    }

    function _setRole(uint8 role, address a, bool grant) internal {
        if (hasRole[role][a] == grant) return;
        hasRole[role][a] = grant;
        if (role == ROLE_COUNCIL) { if (grant) councilSize += 1; else councilSize -= 1; }
        emit RoleChanged(role, a, grant);
    }

    // ───────────────────────── Views ─────────────────────────

    function isCertValid(bytes32 ref) external view returns (bool) {
        (bool r, uint256 exp, uint256 conf) = _welderAt(ref, block.timestamp);
        return r && exp != 0 && block.timestamp <= exp && block.timestamp <= conf + CONFIRMATION_INTERVAL;
    }
}
