// The guided setup, per cloud: one scope question, then optional add-ons. Entry ids are
// app/catalog/entries.yml ids; a missing id is dropped at run time, never guessed at.
import type { Cloud } from './catalog';

export interface ScopeOption { id: string; title: string; sub: string; entries: string[]; rec?: string }
export interface Flow { question: string; lede: string; options: ScopeOption[]; addons: string[] }

export const FLOWS: Record<Cloud, Flow> = {
  azure: {
    question: 'How much of Azure should send logs?',
    lede: 'Pick the widest scope you are allowed to deploy at. You can narrow it later; widening it later means redeploying.',
    options: [
      { id: 'mg', title: 'Every subscription, now and later', sub: 'Assign Azure Policy once at a management group. New subscriptions onboard themselves.', entries: ['azure.event-hub.source', 'azure.policy.log-streams'], rec: 'Recommended above 3 subscriptions' },
      { id: 'sub', title: 'One subscription', sub: 'Stream a single subscription’s Activity Log. Good for a pilot; nothing else is touched.', entries: ['azure.event-hub.source', 'azure.activity-log.subscription'] },
      { id: 'tenant', title: 'Identity logs only', sub: 'Entra ID sign-in, audit and risk logs for the whole tenant, set once.', entries: ['azure.event-hub.source', 'azure.entra.diagnostics'] },
      { id: 'sentinel', title: 'Send Abstract data to Microsoft Sentinel', sub: 'The Sentinel destination: its own table and data collection rule, and nothing else in the workspace.', entries: ['azure.sentinel.destination'] },
    ],
    addons: ['azure.entra.diagnostics', 'azure.event-hub.health-alerts', 'azure.policy.app-registration', 'azure.automation.app-registration', 'azure.sentinel.destination', 'azure.sentinel.destination-with-app', 'azure.sentinel.destination-graph', 'azure.event-hub.destination', 'azure.key-vault.role-assignment', 'azure.managed-app'],
  },
  aws: {
    question: 'What should AWS send, and from where?',
    lede: 'Most AWS logs already land in S3. One stack covers them; the other paths are for logs that do not.',
    options: [
      { id: 'single', title: 'One S3-delivered source per stack', sub: 'One template, with a SourceType parameter: CloudTrail, CloudFront, load balancer, Route 53 Resolver, S3 access, VPC Flow, WAF or generic S3.', entries: ['aws.s3-sqs.cloudformation'], rec: 'Covers most AWS onboarding' },
      { id: 'org', title: 'The same, in every account of an organization', sub: 'Roll the stack out with StackSets.', entries: ['aws.stacksets'] },
      { id: 'multi', title: 'Several sources in one deploy', sub: 'A master stack nests the per-source templates, so one deploy enables any mix of sources.', entries: ['aws.multi-source'] },
      { id: 'tf', title: 'S3 and SQS with Terraform', sub: 'The same path for teams that deploy with Terraform.', entries: ['aws.s3-sqs.terraform'] },
      { id: 'cwl', title: 'CloudWatch Logs', sub: 'For logs that live in CloudWatch rather than S3.', entries: ['aws.cloudwatch-logs'] },
      { id: 'kinesis', title: 'A Kinesis stream', sub: 'For logs already on Kinesis.', entries: ['aws.kinesis'] },
      { id: 'waf', title: 'WAF through Security Lake', sub: 'WAF logs delivered by Amazon Security Lake.', entries: ['aws.waf-security-lake'] },
    ],
    addons: ['aws.iam-role-s3-sqs', 'aws.cloudwatch-logs', 'aws.kinesis', 'aws.waf-security-lake'],
  },
  gcp: {
    question: 'How much of Google Cloud should send logs?',
    lede: 'Almost everything in Google Cloud is a Cloud Logging entry. One Log Router sink at the widest scope you own sends all of it.',
    options: [
      { id: 'org', title: 'The whole organization, future projects included', sub: 'An organization sink through the Log Router to Pub/Sub.', entries: ['gcp.pubsub.audit-logs'], rec: 'Recommended' },
      { id: 'folder', title: 'One folder', sub: 'The same sink, scoped to a folder.', entries: ['gcp.org-sink.folder'] },
      { id: 'project', title: 'One project, as a pilot', sub: 'A project sink to try the path end to end.', entries: ['gcp.org-sink.project-pilot'] },
      { id: 'gcs', title: 'Logs already in a GCS bucket', sub: 'Pub/Sub notifications for objects that land in a bucket.', entries: ['gcp.gcs.pubsub-notifications'] },
    ],
    addons: ['gcp.bootstrap', 'gcp.workspace', 'gcp.audit-config', 'gcp.scc-findings', 'gcp.gcs-archive', 'gcp.gcs.pubsub-notifications', 'gcp.monitoring', 'gcp.asset-inventory'],
  },
};
