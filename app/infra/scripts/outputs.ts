import { execFileSync } from 'node:child_process';
import { CloudFormationClient, DescribeStacksCommand } from '@aws-sdk/client-cloudformation';

export const region = 'us-east-1';
export const STACK = 'CloudOnboardingStaging';

export async function outputs(): Promise<Record<string, string>> {
  const s = await new CloudFormationClient({ region }).send(new DescribeStacksCommand({ StackName: STACK }));
  return Object.fromEntries((s.Stacks?.[0]?.Outputs ?? []).map((o) => [o.OutputKey!, o.OutputValue!]));
}

/** The macOS keychain holds the e2e user's password and TOTP secret; nothing is written to a file. */
export const keychain = {
  get(service: string): string | null {
    try {
      return execFileSync('security', ['find-generic-password', '-s', service, '-w'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
    } catch {
      return null;
    }
  },
  set(service: string, value: string): void {
    execFileSync('security', ['add-generic-password', '-U', '-s', service, '-a', 'cloud-onboarding', '-w', value]);
  },
};
