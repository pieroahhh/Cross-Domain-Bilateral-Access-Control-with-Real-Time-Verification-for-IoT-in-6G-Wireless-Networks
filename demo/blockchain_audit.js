const fs = require("fs");
const path = require("path");
const { performance } = require("perf_hooks");
const { createRequire } = require("module");

const crossDomainRequire = createRequire(
  path.resolve(__dirname, "../Cross_Domain/crossdomain/package.json"),
);
const solc = crossDomainRequire("solc");
const { ethers } = crossDomainRequire("ethers");

function suppressGanacheUwsWarning() {
  const originalStderrWrite = process.stderr.write.bind(process.stderr);
  let suppressingUwsBlock = false;

  process.stderr.write = (chunk, encoding, callback) => {
    const message = String(chunk);

    if (message.includes("This version of µWS is not compatible")) {
      suppressingUwsBlock = true;
      if (typeof callback === "function") {
        callback();
      }
      return true;
    }

    if (suppressingUwsBlock) {
      if (message.includes("Falling back to a NodeJS implementation")) {
        suppressingUwsBlock = false;
      }
      if (typeof callback === "function") {
        callback();
      }
      return true;
    }

    return originalStderrWrite(chunk, encoding, callback);
  };
}

function loadGanache() {
  suppressGanacheUwsWarning();
  return crossDomainRequire("ganache");
}

const ganache = loadGanache();

const CONTRACT_SOURCE = `
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract PatientAuditTrail {
    struct PolicyRecord {
        bytes32 policyHash;
        bool exists;
    }

    mapping(bytes32 => PolicyRecord) private policies;
    mapping(bytes32 => mapping(address => bool)) private authorizations;

    event PolicyStored(bytes32 indexed resourceId, bytes32 indexed policyHash);
    event AuthorizationSet(
        bytes32 indexed resourceId,
        address indexed requester,
        bool allowed,
        bytes32 authorizationHash
    );
    event PhaseLogged(
        bytes32 indexed resourceId,
        address indexed requester,
        uint256 indexed phaseIndex,
        string phaseName,
        bytes32 phaseHash
    );

    function storePolicy(bytes32 resourceId, bytes32 policyHash) external {
        policies[resourceId] = PolicyRecord(policyHash, true);
        emit PolicyStored(resourceId, policyHash);
    }

    function setAuthorization(
        bytes32 resourceId,
        address requester,
        bool allowed,
        bytes32 authorizationHash
    ) external {
        require(policies[resourceId].exists, "policy missing");
        authorizations[resourceId][requester] = allowed;
        emit AuthorizationSet(resourceId, requester, allowed, authorizationHash);
    }

    function logPhase(
        bytes32 resourceId,
        address requester,
        uint256 phaseIndex,
        string calldata phaseName,
        bytes32 phaseHash
    ) external {
        require(policies[resourceId].exists, "policy missing");
        require(authorizations[resourceId][requester], "not authorized");
        emit PhaseLogged(resourceId, requester, phaseIndex, phaseName, phaseHash);
    }
}
`;

function parseInputPath() {
  const index = process.argv.indexOf("--input");
  if (index === -1 || !process.argv[index + 1]) {
    throw new Error("--input is required");
  }
  return process.argv[index + 1];
}

function compileContract() {
  const input = {
    language: "Solidity",
    sources: {
      "PatientAuditTrail.sol": {
        content: CONTRACT_SOURCE,
      },
    },
    settings: {
      outputSelection: {
        "*": {
          "*": ["abi", "evm.bytecode"],
        },
      },
    },
  };

  const output = JSON.parse(solc.compile(JSON.stringify(input)));
  const errors = output.errors || [];
  const fatalErrors = errors.filter((error) => error.severity === "error");
  if (fatalErrors.length > 0) {
    throw new Error(fatalErrors.map((error) => error.formattedMessage).join("\n"));
  }

  return output.contracts["PatientAuditTrail.sol"].PatientAuditTrail;
}

async function runTransaction(txPromise) {
  const start = performance.now();
  const tx = await txPromise;
  const receipt = await tx.wait();
  return {
    tx_hash: receipt.hash,
    block_number: Number(receipt.blockNumber),
    gas_used: receipt.gasUsed ? receipt.gasUsed.toString() : null,
    elapsed_ms: performance.now() - start,
  };
}

async function main() {
  const inputPath = parseInputPath();
  const payload = JSON.parse(fs.readFileSync(inputPath, "utf8"));
  const compiled = compileContract();

  const ganacheProvider = ganache.provider({
    logging: { quiet: true },
    wallet: { totalAccounts: 2 },
    chain: { chainId: 1337 },
    miner: { blockTime: 0 },
  });
  const provider = new ethers.BrowserProvider(ganacheProvider);
  const signer = await provider.getSigner(0);
  const requester = await provider.getSigner(1);
  const requesterAddress = await requester.getAddress();

  const factory = new ethers.ContractFactory(
    compiled.abi,
    compiled.evm.bytecode.object,
    signer,
  );

  const deployStart = performance.now();
  const contract = await factory.deploy();
  await contract.waitForDeployment();
  const deployMs = performance.now() - deployStart;

  const policyStore = await runTransaction(
    contract.storePolicy(payload.resource_id, payload.policy_hash),
  );
  const authorizationSet = await runTransaction(
    contract.setAuthorization(
      payload.resource_id,
      requesterAddress,
      true,
      payload.authorization_hash,
    ),
  );

  const phaseLogs = [];
  for (const phase of payload.phases) {
    const receipt = await runTransaction(
      contract.logPhase(
        payload.resource_id,
        requesterAddress,
        phase.phase_index,
        phase.phase_name,
        phase.phase_hash,
      ),
    );
    phaseLogs.push({
      phase_index: phase.phase_index,
      phase_name: phase.phase_name,
      phase_hash: phase.phase_hash,
      ...receipt,
    });
  }

  console.log(
    JSON.stringify({
      status: "ok",
      backend: "embedded_ganache",
      chain_id: 1337,
      requester_address: requesterAddress,
      contract_address: await contract.getAddress(),
      timings_ms: {
        deploy: deployMs,
        policy_store: policyStore.elapsed_ms,
        authorization_set: authorizationSet.elapsed_ms,
        phase_log_total: phaseLogs.reduce((sum, row) => sum + row.elapsed_ms, 0),
      },
      setup_transactions: {
        policy_store: policyStore,
        authorization_set: authorizationSet,
      },
      phase_logs: phaseLogs,
    }),
  );
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
