const solc = require("solc");
const { ethers } = require("ethers");
const { performance } = require("perf_hooks");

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
  return require("ganache");
}

const ganache = loadGanache();

const CONTRACT_SOURCE = `
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract AccessControlBenchmark {
    struct Delegation {
        bytes32 policyHash;
        bool exists;
    }

    mapping(bytes32 => Delegation) private delegations;
    mapping(bytes32 => mapping(address => bool)) private authorizations;

    event PolicyStored(bytes32 indexed resourceId, bytes32 policyHash);
    event AuthorizationSet(bytes32 indexed resourceId, address indexed requester, bool allowed);
    event AuditLogged(bytes32 indexed resourceId, address indexed requester, bytes32 actionHash);

    function storePolicy(bytes32 resourceId, bytes32 policyHash) external {
        delegations[resourceId] = Delegation(policyHash, true);
        emit PolicyStored(resourceId, policyHash);
    }

    function setAuthorization(bytes32 resourceId, address requester, bool allowed) external {
        require(delegations[resourceId].exists, "policy missing");
        authorizations[resourceId][requester] = allowed;
        emit AuthorizationSet(resourceId, requester, allowed);
    }

    function isAuthorized(bytes32 resourceId, address requester) external view returns (bool) {
        return authorizations[resourceId][requester];
    }

    function getPolicy(bytes32 resourceId) external view returns (bytes32) {
        require(delegations[resourceId].exists, "policy missing");
        return delegations[resourceId].policyHash;
    }

    function logAudit(bytes32 resourceId, address requester, bytes32 actionHash) external {
        require(authorizations[resourceId][requester], "not authorized");
        emit AuditLogged(resourceId, requester, actionHash);
    }
}
`;

function parseIterations() {
  const index = process.argv.indexOf("--iterations");
  if (index === -1 || !process.argv[index + 1]) {
    return 50;
  }
  const value = Number(process.argv[index + 1]);
  if (!Number.isInteger(value) || value <= 0) {
    throw new Error("--iterations must be a positive integer");
  }
  return value;
}

function compileContract() {
  const input = {
    language: "Solidity",
    sources: {
      "AccessControlBenchmark.sol": {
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

  return output.contracts["AccessControlBenchmark.sol"].AccessControlBenchmark;
}

function average(values) {
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function percentile(values, percentileValue) {
  const sorted = [...values].sort((left, right) => left - right);
  const index = Math.ceil((percentileValue / 100) * sorted.length) - 1;
  return sorted[Math.max(0, Math.min(sorted.length - 1, index))];
}

async function timeTransaction(txPromise) {
  const start = performance.now();
  const tx = await txPromise;
  await tx.wait();
  return performance.now() - start;
}

async function timeRead(readPromiseFactory) {
  const start = performance.now();
  await readPromiseFactory();
  return performance.now() - start;
}

async function main() {
  const iterations = parseIterations();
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

  const policyWriteTimes = [];
  const authorizationWriteTimes = [];
  const policyReadTimes = [];
  const authorizationReadTimes = [];
  const auditWriteTimes = [];
  const accessWorkflowTimes = [];

  for (let index = 0; index < iterations; index += 1) {
    const resourceId = ethers.id(`resource-${index}`);
    const policyHash = ethers.id(`policy-${index}`);
    const actionHash = ethers.id(`audit-${index}`);

    policyWriteTimes.push(
      await timeTransaction(contract.storePolicy(resourceId, policyHash)),
    );
    authorizationWriteTimes.push(
      await timeTransaction(contract.setAuthorization(resourceId, requesterAddress, true)),
    );
    const workflowStart = performance.now();

    const policyReadMs = await timeRead(() => contract.getPolicy(resourceId));
    policyReadTimes.push(policyReadMs);

    const authorizationReadMs = await timeRead(
      () => contract.isAuthorized(resourceId, requesterAddress),
    );
    authorizationReadTimes.push(authorizationReadMs);

    const auditWriteMs = await timeTransaction(
      contract.logAudit(resourceId, requesterAddress, actionHash),
    );
    auditWriteTimes.push(auditWriteMs);
    accessWorkflowTimes.push(performance.now() - workflowStart);
  }

  const result = {
    iterations,
    backend: "ganache",
    deploy_ms: deployMs,
    policy_write_ms: average(policyWriteTimes),
    authorization_write_ms: average(authorizationWriteTimes),
    policy_read_ms: average(policyReadTimes),
    authorization_read_ms: average(authorizationReadTimes),
    audit_write_ms: average(auditWriteTimes),
    access_workflow_ms: average(accessWorkflowTimes),
    access_workflow_p50_ms: percentile(accessWorkflowTimes, 50),
    access_workflow_p95_ms: percentile(accessWorkflowTimes, 95),
  };

  console.log(JSON.stringify(result));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
