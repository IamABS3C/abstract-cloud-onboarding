import { execFileSync } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { deploySh, plan, readOnly, verifySh } from '../src/bundle';
import type { Catalog, Entry, Param } from '../src/catalog';

const param = (name: string, x: Partial<Param> = {}): Param => ({ name, type: 'string', description: '', default: null, default_is_expression: false, required: false, secret: false, allowed: null, ...x });
const entry = (x: Partial<Entry> & Pick<Entry, 'id' | 'cloud' | 'formats'>): Entry => ({
  title: x.id, summary: 's', category: 'source', scope: 'Subscription', transport: 'event-hub', corpus: null, tier: 'validated', tier_evidence: '',
  depends_on_files: [], sources: [], ...x,
});
const catalog: Catalog = {
  version: 1, source: { repo: 'r', commit: 'abc1234', built_at: '' }, held: [], docs: [],
  files: { 'templates/p.bicep': { size: 10, sha256: 'x' }, 'templates/big.yaml': { size: 60_000, sha256: 'y' }, 'templates/tf/main.tf': { size: 5, sha256: 'z' } },
  entries: [
    entry({ id: 'azure.policy', cloud: 'azure', formats: [{ kind: 'bicep', label: 'Bicep', path: 'templates/p.bicep', recommended: true, tier: 'validated', target_scope: 'managementGroup', files: ['templates/p.bicep'],
      parameters: [param('effect', { default: 'DeployIfNotExists', allowed: ['DeployIfNotExists', 'AuditIfNotExists'] }), param('hubName', { required: true }), param('key', { secret: true, required: true })] }],
      verification: [{ check: 'Assignments exist', command: 'az policy assignment list --scope /providers/Microsoft.Management/managementGroups/<mg-id>', healthy: 'one per feature' }, { check: 'Remediation ran', healthy: 'a completed task' }] }),
    entry({ id: 'aws.big', cloud: 'aws', formats: [{ kind: 'cloudformation', label: 'CloudFormation', path: 'templates/big.yaml', recommended: true, tier: 'validated', files: ['templates/big.yaml'],
      parameters: [param('BucketName', { required: true }), param('ExternalId', { secret: true, required: true })] }] }),
    entry({ id: 'gcp.org', cloud: 'gcp', formats: [{ kind: 'terraform', label: 'Terraform', path: 'templates/tf', recommended: true, tier: 'schema-reviewed', files: ['templates/tf/main.tf'],
      parameters: [param('org_id', { required: true }), param('log_categories', { type: 'list(string)' })] }] }),
  ],
};
const bash = (script: string) => { const d = mkdtempSync(join(tmpdir(), 'b-')); const f = join(d, 's.sh'); writeFileSync(f, script); execFileSync('bash', ['-n', f]); };

describe('azure plan', () => {
  const b = { id: 'id-1', name: 'Azure — pilot', cloud: 'azure' as const, target: { managementGroupId: 'mg-x', location: 'eastus2' }, items: [{ entryId: 'azure.policy', formatKind: 'bicep', params: { effect: 'AuditIfNotExists', key: 'nope' } }] };
  const p = plan(b, catalog);
  it('writes an ARM parameter file without the secret, and counts what is missing', () => {
    const s = p.steps[0]!;
    expect(JSON.parse(s.paramContent!).parameters).toEqual({ effect: { value: 'AuditIfNotExists' } });
    expect(s.missing.map((m) => m.name)).toEqual(['hubName']);
    expect(s.secrets.map((m) => m.name)).toEqual(['key']);
  });
  it('deploys at the management group, previews with what-if, and parses as bash', () => {
    const sh = deploySh(p, b);
    expect(sh).toContain('MANAGEMENT_GROUP_ID="${MANAGEMENT_GROUP_ID:-mg-x}"');
    // az requires the full command path before any option.
    expect(sh).toContain('az deployment mg what-if -m "$MANAGEMENT_GROUP_ID" -l "$LOCATION" -n ');
    expect(sh).toContain('az deployment mg create -m "$MANAGEMENT_GROUP_ID" -l "$LOCATION" -n ');
    expect(sh).not.toMatch(/az deployment \w+ -/);
    expect(sh).not.toContain('nope');
    bash(sh);
  });
  it('verify.sh turns placeholders into variables and parses as bash', () => {
    const v = verifySh(p, b);
    expect(v).toContain('PH_mg_id="${PH_mg_id:-mg-x}"');
    expect(v).toContain('emit \'01 Remediation ran\' not_started');
    bash(v);
  });
});

describe('aws plan', () => {
  const b = { id: 'id-2', name: 'AWS', cloud: 'aws' as const, target: { awsRegion: 'us-east-1' }, items: [{ entryId: 'aws.big', formatKind: 'cloudformation', params: { BucketName: 'logs-bucket' } }] };
  const p = plan(b, catalog);
  it('needs an S3 bucket for a big template and prompts for required secrets at run time', () => {
    expect(p.cfnBucket).toBe(true);
    const sh = deploySh(p, b);
    expect(sh).toContain('CFN_S3_BUCKET');
    expect(sh).toContain("read -rs -p 'ExternalId (not echoed, not stored): ' V");
    expect(p.steps[0]!.paramContent).toBe('BucketName=logs-bucket');
    // It needs a secret, so the preview makes no change set; the template is too big to validate inline.
    expect(sh).toContain('Preview skipped for step 1');
    bash(sh);
  });
});

describe('gcp plan', () => {
  const b = { id: 'id-3', name: 'GCP', cloud: 'gcp' as const, target: {}, items: [{ entryId: 'gcp.org', formatKind: 'terraform', params: { org_id: '123', log_categories: '["admin_activity"]' } }] };
  it('writes tfvars JSON beside the module, with lists decoded', () => {
    const p = plan(b, catalog);
    expect(p.steps[0]!.paramFile).toBe('templates/tf/abstract.auto.tfvars.json');
    expect(JSON.parse(p.steps[0]!.paramContent!)).toEqual({ org_id: '123', log_categories: ['admin_activity'] });
    bash(deploySh(p, b));
  });
});

it('refuses a bundle that names a template the catalog no longer has', () => {
  expect(() => plan({ cloud: 'aws', target: {}, items: [{ entryId: 'gone', formatKind: 'x', params: {} }] }, catalog)).toThrow(/no longer has/);
});

it('verify.sh lists queries instead of running them, and prefills placeholders it knows', () => {
  const c2: Catalog = { ...catalog, entries: [entry({ id: 'azure.x', cloud: 'azure', formats: [{ kind: 'bicep', label: 'Bicep', path: 'templates/p.bicep', recommended: true, tier: 'validated', files: ['templates/p.bicep'], parameters: [param('namespaceName')] }],
    verification: [{ check: 'Rows land', command: 'AbstractEventLogs_CL | where TimeGenerated > ago(1h) | count', healthy: 'non-zero' }, { check: 'Hub', command: 'az eventhubs namespace show -g <resource-group> -n <namespace>' }] })] };
  const b = { id: 'i', name: 'n', cloud: 'azure' as const, target: { resourceGroup: 'rg-a' }, items: [{ entryId: 'azure.x', formatKind: 'bicep', params: { namespaceName: 'evhns-a' } }] };
  const v = verifySh(plan(b, c2), b);
  expect(v).toContain("emit '01 Rows land' not_started 'Run this query where the data lands: AbstractEventLogs_CL");
  expect(v).toContain('PH_resource_group="${PH_resource_group:-rg-a}"');
  expect(v).toContain('PH_namespace="${PH_namespace:-evhns-a}"');
  bash(v);
});

describe('readOnly', () => {
  it('allows reads and filters', () => {
    expect(readOnly('az policy assignment list --scope /x --query "[].{n:name}"')).toBe(true);
    expect(readOnly('aws sqs get-queue-attributes --queue-url u | jq .')).toBe(true);
    expect(readOnly('gcloud logging sinks describe s --organization 1')).toBe(true);
    expect(readOnly('az eventhubs namespace show -g rg -n ns \\\n  --query status')).toBe(true);
  });
  it('refuses writes, secrets, substitution and redirection', () => {
    expect(readOnly('az group delete -n rg')).toBe(false);
    expect(readOnly('az eventhubs namespace authorization-rule keys list -g r --namespace-name n -n x')).toBe(false);
    expect(readOnly(['aws', 'secretsmanager', 'get-secret' + '-value', '--secret-id', 'x'].join(' '))).toBe(false);
    expect(readOnly('az group list; rm -rf ~')).toBe(false);
    expect(readOnly('az group list > out.txt')).toBe(false);
    expect(readOnly('echo $(az account get-access-token)')).toBe(false);
    expect(readOnly('curl https://example.com')).toBe(false);
  });
  it('verify.sh lists a write for a person instead of running it, and keeps multi-line commands whole', () => {
    const c3: Catalog = { ...catalog, entries: [entry({ id: 'azure.w', cloud: 'azure', formats: [{ kind: 'bicep', label: 'Bicep', path: 'templates/p.bicep', recommended: true, tier: 'validated', files: ['templates/p.bicep'], parameters: [] }],
      verification: [{ check: 'Danger', command: 'az group delete -n rg --yes' }, { check: 'Two lines', command: 'az group show -n rg \\\n  --query name' }] })] };
    const b = { id: 'i', name: 'n', cloud: 'azure' as const, target: {}, items: [{ entryId: 'azure.w', formatKind: 'bicep', params: {} }] };
    const v = verifySh(plan(b, c3), b);
    expect(v).toContain("emit '01 Danger' not_started 'Not run automatically");
    expect(v).not.toMatch(/o=\$\( \{ az group delete/);
    expect(v).toContain('az group show -n rg \\\n  --query name\n; }');
    bash(v);
  });
});

describe('values still needed', () => {
  it('are asked for at run time on every cloud, and a CloudFormation secret never reaches a change set', () => {
    const az = deploySh(plan({ cloud: 'azure', target: { managementGroupId: 'm', location: 'l' }, items: [{ entryId: 'azure.policy', formatKind: 'bicep', params: {} }] }, catalog), { id: 'a', name: 'a', target: {} });
    expect(az).toContain("read -r -p 'hubName: ' V; A+=('hubName='\"$V\")");
    expect(az).toContain("read -rs -p 'key (not echoed, not stored): ' V");
    bash(az);
    const cfn = deploySh(plan({ cloud: 'aws', target: { awsRegion: 'us-east-1' }, items: [{ entryId: 'aws.big', formatKind: 'cloudformation', params: {} }] }, catalog), { id: 'b', name: 'b', target: {} });
    const preview = cfn.split('if [ "$MODE" = preview ]; then')[1]!.split('else')[0]!;
    expect(preview).not.toContain('--no-execute-changeset');
    expect(preview).not.toContain('ExternalId');
    bash(cfn);
    const tf = deploySh(plan({ cloud: 'gcp', target: {}, items: [{ entryId: 'gcp.org', formatKind: 'terraform', params: {} }] }, catalog), { id: 'c', name: 'c', target: {} });
    expect(tf).toContain('export TF_VAR_org_id="$V"');
    bash(tf);
  });
});
