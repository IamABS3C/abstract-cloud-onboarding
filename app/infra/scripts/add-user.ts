// pnpm --filter @onboarding/infra add-user <email> <admin|security|devops|se>
// Cognito emails a temporary password. At first sign-in the person sets a new one and
// adds an authenticator app, because MFA is required.
import { AdminAddUserToGroupCommand, AdminCreateUserCommand, CognitoIdentityProviderClient } from '@aws-sdk/client-cognito-identity-provider';
import { outputs, region } from './outputs';

const [email, group] = process.argv.slice(2);
const GROUPS = ['admin', 'security', 'devops', 'se'];
if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || !GROUPS.includes(group ?? '')) {
  console.error(`usage: add-user <email> <${GROUPS.join('|')}>`);
  process.exit(2);
}
const o = await outputs();
const cog = new CognitoIdentityProviderClient({ region });
await cog.send(new AdminCreateUserCommand({ UserPoolId: o.UserPoolId, Username: email, UserAttributes: [{ Name: 'email', Value: email }, { Name: 'email_verified', Value: 'true' }], DesiredDeliveryMediums: ['EMAIL'] }));
await cog.send(new AdminAddUserToGroupCommand({ UserPoolId: o.UserPoolId, Username: email, GroupName: group }));
console.log(`Invited ${email} (${group}). They sign in at ${o.WebOrigin}`);
