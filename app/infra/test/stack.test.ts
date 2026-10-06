import { mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { beforeAll, expect, it } from 'vitest';
import { OnboardingStack } from '../lib/onboarding-stack';

let t: Template;
beforeAll(() => {
  for (const d of ['data', 'launch']) mkdirSync(join(import.meta.dirname, '../../.build', d), { recursive: true });
  t = Template.fromStack(new OnboardingStack(new App(), 'T', { env: { account: '111111111111', region: 'us-east-1' } }));
}, 120_000);

it('exactly one bucket is public, and only for GetObject under templates/', () => {
  t.resourcePropertiesCountIs('AWS::S3::BucketPolicy', { PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({ Effect: 'Allow', Principal: { AWS: '*' } })]) } }, 1);
  t.hasResourceProperties('AWS::S3::BucketPolicy', { PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({
    Effect: 'Allow', Principal: { AWS: '*' }, Action: 's3:GetObject', Resource: { 'Fn::Join': ['', [Match.anyValue(), '/templates/*']] },
  })]) } });
  t.resourcePropertiesCountIs('AWS::S3::Bucket', { PublicAccessBlockConfiguration: Match.objectLike({ BlockPublicPolicy: false }) }, 1);
  t.hasResourceProperties('AWS::S3::Bucket', { PublicAccessBlockConfiguration: { BlockPublicAcls: true, IgnorePublicAcls: true, BlockPublicPolicy: false, RestrictPublicBuckets: false } });
});

it('the data bucket stays fully private', () => {
  t.resourcePropertiesCountIs('AWS::S3::Bucket', { PublicAccessBlockConfiguration: { BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true } }, 1);
});

it('the SPA rewrite leaves zips alone, so downloads are not turned into index.html', () => {
  const app = Object.values(t.findResources('AWS::Amplify::App'))[0] as { Properties: { CustomRules: { Source: string }[] } };
  expect(app.Properties.CustomRules[0]!.Source).toContain('|zip)');
});

it('outputs the Launch Stack bucket URL', () => {
  t.hasOutput('LaunchBucketUrl', {});
  t.hasOutput('LaunchBucket', {});
});

it('names the Launch Stack bucket from tools/templates/launch.json', () => {
  const cfg = JSON.parse(readFileSync(join(import.meta.dirname, '../../../tools/templates/launch.json'), 'utf8'));
  t.hasResourceProperties('AWS::S3::Bucket', { BucketName: cfg.bucket, PublicAccessBlockConfiguration: Match.objectLike({ BlockPublicPolicy: false }) });
});
