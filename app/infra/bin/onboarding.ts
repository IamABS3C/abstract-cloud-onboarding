import { App, Tags } from 'aws-cdk-lib';
import { OnboardingStack } from '../lib/onboarding-stack';

const app = new App();
const stack = new OnboardingStack(app, 'CloudOnboardingStaging', { env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'us-east-1' } });
Tags.of(stack).add('app', 'abstract-cloud-onboarding');
Tags.of(stack).add('stage', 'staging');
