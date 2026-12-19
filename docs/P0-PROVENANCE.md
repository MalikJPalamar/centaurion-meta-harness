# P0: private signed workspace-handoff statement

The producer emits a single-subject [in-toto Statement v1](https://github.com/in-toto/attestation/blob/v1.0.2/spec/v1/statement.md). Its `subject[0].digest.sha256` is the hash of the exact payload bytes and its `predicateType` is the versioned Centaurion workspace-handoff profile. An external trusted signer signs the exact statement bytes in a Sigstore message-signature bundle. This is not a DSSE envelope, keyless identity attestation, public timestamp, or proof that the producer behaved correctly.

The caller supplies the executable path, trusted public key and its SHA-256 pin, and expected context from trusted host configuration and approved request records. Do not select any of them from the imported packet. The context binds the event and workspace IDs, approval ID, policy version, and either the prior verified statement's exact-byte SHA-256 or an explicit null genesis. A caller must separately evaluate policy and current approvals, atomically consume an event or approval exactly once, and verify any longer provenance chain against a trusted checkpoint. A valid signature alone does not grant authorization or prove replay protection. This slice does not implement issuer operations, key rotation, independent recovery, policy enforcement, or full T09.

The verifier rejects mismatched payload/context, duplicate JSON keys, the wrong bundle profile, inaccessible files, final symlinks, signing-key mismatch, the wrong Cosign version, and verifier errors. It gives Cosign snapshots in an isolated temporary directory with no ambient credentials. Use the returned `VerifiedHandoff.artifact_bytes` for downstream validation or restore, not a second read of the input path. The limit is 32 MiB for this P0 payload. The CLI exposes digests, not imported content.

The private profile trusts a locally configured public key and requires no public log entry and no signed time: `--rekor-threshold=0 --timestamp-threshold=0`. It refuses packet-supplied certificate identities and non-empty transparency or timestamp evidence. This profile is not interchangeable with public keyless policy or its transparency guarantees. No production trust roots are bundled.

## Commands and reproducibility

Use an independently installed and verified [Cosign v3.1.7](https://github.com/sigstore/cosign/releases/tag/v3.1.7) binary, Apache-2.0. Test environment: Linux x86_64, Python 3.12.16; official linux-amd64 release asset SHA-256 `51c91de4d1a42872db0067b48518175e8cb08f6c1d53c21bdc8cb1c552f53afe`. Verify any other platform's binary against its own official release asset digest.

```sh
CENTAURION_TEST_COSIGN=/absolute/path/to/cosign \
  python3 -m unittest discover -s tests -p test_provenance.py -v
```

All 14 tests passed in the stated Linux environment, including four real Cosign cases. Without the environment variable, ten validation tests run and the four real-engine cases are visibly skipped. The real-engine tests create disposable synthetic signing pairs inside temporary directories; no private key, generated bundle, real workspace material, or credentials are committed or sent anywhere. Keyed fixture signing explicitly disables public-log upload and default remote signing configuration. Verification then checks acceptance, denial through the CLI, byte-level tampering, and wrong signer.

For a synthetic payload only, issue and verify the statement using the same subprocess and context values as the tests:

```sh
python3 -m centaurion.provenance statement --artifact synthetic.bin \
  --event-id event-01 --workspace-id synthetic-01 --approval-id approval-01 \
  --policy-version policy-01 > statement.json

python3 -m centaurion.provenance verify --artifact synthetic.bin \
  --statement statement.json --bundle statement.sigstore.json \
  --cosign /absolute/path/to/cosign --trusted-key /trusted/cosign.pub \
  --trusted-key-sha256 '${PINNED_KEY_SHA256}' \
  --event-id event-01 --workspace-id synthetic-01 --approval-id approval-01 \
  --policy-version policy-01
```

Pass the real host-configured hash instead of the placeholder, and set `--parent-statement-sha256` on both invocations for an event following a trusted statement. The included test generates the signed bundle; the verifier never signs or issues approvals.
