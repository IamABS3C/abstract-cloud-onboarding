import { expect, it } from 'vitest';
import { type Template, filterTemplates, launchStackUrl, needsSignIn, roleName } from '../src/catalog';

const t = (id: string, cloud: Template['cloud'], role: string, title: string) => ({ id, cloud, role, title, summary: `${title} summary` }) as Template;
const all = [t('aws-source-a', 'aws', 'source', 'CloudTrail logs'), t('azure-foundation-b', 'azure', 'foundation', 'Event hub'), t('gcp-source-c', 'gcp', 'source', 'Audit logs')];

it('builds the CloudFormation Launch Stack URL from the public bucket', () => {
  expect(launchStackUrl('https://b.s3.us-east-1.amazonaws.com', 'templates/aws/aws-source-a/template.yaml', 'eu-west-1', 'aws-source-a'))
    .toBe('https://eu-west-1.console.aws.amazon.com/cloudformation/home?region=eu-west-1#/stacks/create/review?templateURL=https%3A%2F%2Fb.s3.us-east-1.amazonaws.com%2Ftemplates%2Faws%2Faws-source-a%2Ftemplate.yaml&stackName=abstract-source-a');
});

it('filters by cloud, role and text', () => {
  expect(filterTemplates(all, { cloud: 'all', role: '', q: '' }).map((x) => x.id)).toEqual(['aws-source-a', 'azure-foundation-b', 'gcp-source-c']);
  expect(filterTemplates(all, { cloud: 'gcp', role: '', q: '' }).map((x) => x.id)).toEqual(['gcp-source-c']);
  expect(filterTemplates(all, { cloud: 'all', role: 'source', q: 'cloudtrail' }).map((x) => x.id)).toEqual(['aws-source-a']);
  expect(roleName('foundation')).toBe('Set up first');
});

it('only staff pages need sign-in', () => {
  for (const p of ['/', '/templates', '/templates/aws-source-a']) expect(needsSignIn(p)).toBe(false);
  for (const p of ['/use-cases', '/notes', '/assurance', '/notes/']) expect(needsSignIn(p)).toBe(true);
});

it('the sign-in gate ignores case, as the router does', () => {
  for (const p of ['/NOTES', '/Notes', '/Assurance/', '/USE-CASES', '/Use-Cases//']) expect(needsSignIn(p)).toBe(true);
  for (const p of ['/Templates', '/TEMPLATES/aws-source-a', '/Setup/aws']) expect(needsSignIn(p)).toBe(false);
});
