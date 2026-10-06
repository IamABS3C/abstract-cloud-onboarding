import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from 'aws-cdk-lib';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import * as amplify from 'aws-cdk-lib/aws-amplify';
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpJwtAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as nodejs from 'aws-cdk-lib/aws-lambda-nodejs';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import type { Construct } from 'constructs';

const STAGE = 'staging';
const DEV_ORIGIN = 'http://localhost:5180';

/**
 * Cloud Onboarding, standalone (repo app/README.md). One stack:
 *   Amplify Hosting (static SPA, no data in it) → Cognito sign-in (TOTP MFA required, invite only)
 *   → HTTP API + JWT authorizer → one Lambda → private S3 (catalog + template files). Nothing is stored per user.
 * The SPA shell and the public catalog are public; staff data comes from the API after sign-in.
 * Launch Stack templates sit in a separate bucket anyone can read (templates/* only) and no one can list.
 */
export class OnboardingStack extends Stack {
  constructor(scope: Construct, id: string, props: StackProps) {
    super(scope, id, props);

    // Hosting first: its default domain is the origin every other piece trusts.
    const hosting = new amplify.CfnApp(this, 'Web', {
      name: `abstract-cloud-onboarding-${STAGE}`,
      platform: 'WEB',
      description: 'Abstract Cloud Onboarding (standalone). Deployed from app/web by scripts/deploy-web.ts.',
      customRules: [
        { source: '</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|zip)$)([^.]+$)/>', target: '/index.html', status: '200' },
      ],
    });
    const branch = new amplify.CfnBranch(this, 'WebMain', { appId: hosting.attrAppId, branchName: 'main', stage: 'PRODUCTION', enableAutoBuild: false });
    const origin = `https://main.${hosting.attrDefaultDomain}`;
    const origins = [origin, DEV_ORIGIN];

    // Sign-in. Invite only, and MFA is required with an authenticator app (no SMS).
    const pool = new cognito.UserPool(this, 'Users', {
      userPoolName: `cloud-onboarding-${STAGE}`,
      selfSignUpEnabled: false,
      signInAliases: { email: true },
      mfa: cognito.Mfa.REQUIRED,
      mfaSecondFactor: { otp: true, sms: false },
      passwordPolicy: { minLength: 14, requireSymbols: false },
      accountRecovery: cognito.AccountRecovery.EMAIL_ONLY,
      userInvitation: {
        emailSubject: 'Your Abstract Cloud Onboarding account',
        emailBody: 'You have been invited to Abstract Cloud Onboarding. Your username is {username} and your temporary password is {####}. At first sign-in you set a new password and add an authenticator app.',
      },
      removalPolicy: RemovalPolicy.RETAIN,
    });
    // Groups are labels for who someone is (admin, security, devops, se); nothing in the app is gated on them yet.
    for (const g of ['admin', 'security', 'devops', 'se']) new cognito.CfnUserPoolGroup(this, `Group-${g}`, { userPoolId: pool.userPoolId, groupName: g });
    const domain = pool.addDomain('Domain', { cognitoDomain: { domainPrefix: `abs-onboarding-${STAGE}-${this.account.slice(-4)}` } });
    const web = pool.addClient('WebClient', {
      generateSecret: false,
      authFlows: { userSrp: true },
      oAuth: {
        flows: { authorizationCodeGrant: true },
        scopes: [cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL, cognito.OAuthScope.PROFILE],
        callbackUrls: origins.map((o) => `${o}/auth/callback`),
        logoutUrls: origins.map((o) => `${o}/`),
      },
      idTokenValidity: Duration.hours(1), accessTokenValidity: Duration.hours(1), refreshTokenValidity: Duration.hours(12),
      authSessionValidity: Duration.minutes(15), // enrolling an authenticator outlasts the 3-minute default
      preventUserExistenceErrors: true,
    });
    // The end-to-end check signs in with AWS credentials, never from a browser.
    const e2e = pool.addClient('E2eClient', { generateSecret: false, authFlows: { adminUserPassword: true }, idTokenValidity: Duration.minutes(15), accessTokenValidity: Duration.minutes(15), refreshTokenValidity: Duration.hours(1) });

    // The data plane. Private and TLS-only; rebuilt from the repo on every infra deploy.
    const data = new s3.Bucket(this, 'Data', {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      encryption: s3.BucketEncryption.S3_MANAGED,
      versioned: true,
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    new s3deploy.BucketDeployment(this, 'DataDeploy', {
      sources: [s3deploy.Source.asset(join(import.meta.dirname, '../../.build/data'))],
      destinationBucket: data,
      prune: true,
      memoryLimit: 512,
    });

    // Launch Stack: CloudFormation only opens a template from S3, so the published AWS templates
    // whose formats include launch-stack are copied here. Readable by anyone under templates/,
    // listable by no one, written only by this deployment from the gated mirror build.
    // A fixed name, from the same file the README generator reads, so the Launch Stack buttons on
    // GitHub keep working when this stack is rebuilt.
    const launchCfg = JSON.parse(readFileSync(join(import.meta.dirname, '../../../tools/templates/launch.json'), 'utf8')) as { bucket: string };
    const launch = new s3.Bucket(this, 'LaunchTemplates', {
      bucketName: launchCfg.bucket,
      blockPublicAccess: new s3.BlockPublicAccess({ blockPublicAcls: true, ignorePublicAcls: true, blockPublicPolicy: false, restrictPublicBuckets: false }),
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
      enforceSSL: true,
      encryption: s3.BucketEncryption.S3_MANAGED,
      versioned: true,
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    launch.addToResourcePolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject'], principals: [new iam.AnyPrincipal()], resources: [launch.arnForObjects('templates/*')],
    }));
    new s3deploy.BucketDeployment(this, 'LaunchDeploy', {
      sources: [s3deploy.Source.asset(join(import.meta.dirname, '../../.build/launch'))],
      destinationBucket: launch,
      prune: true,
      contentType: 'text/yaml',
    });

    const fn = new nodejs.NodejsFunction(this, 'ApiFn', {
      entry: join(import.meta.dirname, '../../api/src/handler.ts'),
      runtime: lambda.Runtime.NODEJS_22_X,
      architecture: lambda.Architecture.ARM_64,
      memorySize: 512,
      timeout: Duration.seconds(20),
      environment: { DATA_BUCKET: data.bucketName, STAGE },
      logGroup: new logs.LogGroup(this, 'ApiLogs', { retention: logs.RetentionDays.ONE_MONTH, removalPolicy: RemovalPolicy.DESTROY }),
      bundling: { format: nodejs.OutputFormat.ESM, target: 'node22', mainFields: ['module', 'main'], banner: "import { createRequire } from 'module'; const require = createRequire(import.meta.url);" },
    });
    data.grantRead(fn);

    const api = new apigw.HttpApi(this, 'Api', {
      corsPreflight: {
        allowOrigins: origins, allowHeaders: ['authorization', 'content-type'],
        allowMethods: [apigw.CorsHttpMethod.GET, apigw.CorsHttpMethod.POST], maxAge: Duration.hours(1),
      },
    });
    const integration = new HttpLambdaIntegration('ApiIntegration', fn);
    const authorizer = new HttpJwtAuthorizer('Jwt', `https://cognito-idp.${this.region}.amazonaws.com/${pool.userPoolId}`, { jwtAudience: [web.userPoolClientId, e2e.userPoolClientId] });
    api.addRoutes({ path: '/health', methods: [apigw.HttpMethod.GET], integration });
    // Explicit methods, not ANY: a CORS preflight must never reach the JWT authorizer.
    api.addRoutes({ path: '/{proxy+}', methods: [apigw.HttpMethod.GET, apigw.HttpMethod.POST], integration, authorizer });
    // Throttle the whole API; this is a handful of people, not a public service.
    (api.defaultStage!.node.defaultChild as apigw.CfnStage).defaultRouteSettings = { throttlingBurstLimit: 50, throttlingRateLimit: 20 };

    // The security headers (CSP naming exactly this API and Cognito) are set on the Amplify app by
    // scripts/deploy-web.ts: here they would make a cycle, since the API's CORS names the app's domain.
    const cognitoHost = `${domain.domainName}.auth.${this.region}.amazoncognito.com`;

    new CfnOutput(this, 'WebAppId', { value: hosting.attrAppId });
    new CfnOutput(this, 'WebBranch', { value: branch.branchName });
    new CfnOutput(this, 'WebOrigin', { value: origin });
    new CfnOutput(this, 'ApiUrl', { value: api.apiEndpoint });
    new CfnOutput(this, 'UserPoolId', { value: pool.userPoolId });
    new CfnOutput(this, 'UserPoolClientId', { value: web.userPoolClientId });
    new CfnOutput(this, 'E2eClientId', { value: e2e.userPoolClientId });
    new CfnOutput(this, 'CognitoDomain', { value: cognitoHost });
    new CfnOutput(this, 'CognitoAuthority', { value: `https://cognito-idp.${this.region}.amazonaws.com/${pool.userPoolId}` });
    new CfnOutput(this, 'DataBucket', { value: data.bucketName });
    new CfnOutput(this, 'LaunchBucket', { value: launch.bucketName });
    new CfnOutput(this, 'LaunchBucketUrl', { value: `https://${launch.bucketRegionalDomainName}` });
  }
}
