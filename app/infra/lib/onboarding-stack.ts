import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from 'aws-cdk-lib';
import { join } from 'node:path';
import * as amplify from 'aws-cdk-lib/aws-amplify';
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpJwtAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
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
 *   → HTTP API + JWT authorizer → one Lambda → private S3 (catalog + template files) and DynamoDB (bundles).
 * The SPA shell is public; everything it shows comes from the API, so nothing is readable without signing in.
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
        { source: '</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>', target: '/index.html', status: '200' },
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
    // security: may approve a bundle it did not build. admin: may do anything. devops/se: labels only.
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

    const table = new dynamodb.TableV2(this, 'Bundles', {
      partitionKey: { name: 'pk', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'sk', type: dynamodb.AttributeType.STRING },
      billing: dynamodb.Billing.onDemand(),
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      globalSecondaryIndexes: [{ indexName: 'byUpdated', partitionKey: { name: 'gsi1pk', type: dynamodb.AttributeType.STRING }, sortKey: { name: 'gsi1sk', type: dynamodb.AttributeType.STRING } }],
      removalPolicy: RemovalPolicy.RETAIN,
    });

    const fn = new nodejs.NodejsFunction(this, 'ApiFn', {
      entry: join(import.meta.dirname, '../../api/src/handler.ts'),
      runtime: lambda.Runtime.NODEJS_22_X,
      architecture: lambda.Architecture.ARM_64,
      memorySize: 512,
      timeout: Duration.seconds(20),
      environment: { DATA_BUCKET: data.bucketName, TABLE: table.tableName, STAGE },
      logGroup: new logs.LogGroup(this, 'ApiLogs', { retention: logs.RetentionDays.ONE_MONTH, removalPolicy: RemovalPolicy.DESTROY }),
      bundling: { format: nodejs.OutputFormat.ESM, target: 'node22', mainFields: ['module', 'main'], banner: "import { createRequire } from 'module'; const require = createRequire(import.meta.url);" },
    });
    data.grantRead(fn);
    table.grantReadWriteData(fn);

    const api = new apigw.HttpApi(this, 'Api', {
      corsPreflight: {
        allowOrigins: origins, allowHeaders: ['authorization', 'content-type'],
        allowMethods: [apigw.CorsHttpMethod.GET, apigw.CorsHttpMethod.POST, apigw.CorsHttpMethod.PUT], maxAge: Duration.hours(1),
      },
    });
    const integration = new HttpLambdaIntegration('ApiIntegration', fn);
    const authorizer = new HttpJwtAuthorizer('Jwt', `https://cognito-idp.${this.region}.amazonaws.com/${pool.userPoolId}`, { jwtAudience: [web.userPoolClientId, e2e.userPoolClientId] });
    api.addRoutes({ path: '/health', methods: [apigw.HttpMethod.GET], integration });
    // Explicit methods, not ANY: a CORS preflight must never reach the JWT authorizer.
    api.addRoutes({ path: '/{proxy+}', methods: [apigw.HttpMethod.GET, apigw.HttpMethod.POST, apigw.HttpMethod.PUT], integration, authorizer });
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
    new CfnOutput(this, 'Table', { value: table.tableName });
  }
}
