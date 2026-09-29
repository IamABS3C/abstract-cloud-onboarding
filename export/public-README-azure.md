# Abstract Security — Azure templates

Everything needed to send Azure logs to Abstract. Each template lists what it creates and what it never touches; you deploy it in your own account, with your own credentials.

| | Template | Scope | Deploy |
|---|---|---|---|
| <img src="images/diagrams/azure-eventhub-source.png" width="180" alt=""> | **Azure logs to Event Hubs, the base every Azure source builds on** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsource%2Feventhub-source.createUiDefinition.json) |
| <img src="images/diagrams/azure-activity-log-subscription.png" width="180" alt=""> | **One subscription's Activity Log to Event Hub** | Subscription | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsubscription%2Factivitylog.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fsubscription%2Factivitylog.uiFormDefinition.json) |
| <img src="images/diagrams/azure-entra-diagnostics.png" width="180" alt=""> | **Entra ID identity logs to Event Hub, once per tenant** | Tenant | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Ftenant%2Fentra-diagnostics.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Ftenant%2Fentra-diagnostics.uiFormDefinition.json) |
| <img src="images/diagrams/azure-policy-at-scale.png" width="180" alt=""> | **Onboard every Azure subscription, current and future, with Azure Policy** | Management group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-logstreams-policy.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-logstreams-policy.uiFormDefinition.json) |
| <img src="images/diagrams/azure.policy.app-registration.png" width="180" alt=""> | **Per-subscription Entra app registrations through Azure Policy** | Management group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-appreg-policy.azuredeploy.json/uiFormDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fpolicy%2Fabstract-appreg-policy.uiFormDefinition.json) |
| <img src="images/diagrams/azure.automation.app-registration.png" width="180" alt=""> | **Per-subscription Entra app registrations, event-driven** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fautomation%2Fabstract-appreg-automation.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fautomation%2Fabstract-appreg-automation.createUiDefinition.json) |
| <img src="images/diagrams/azure-eventhub-health-alerts.png" width="180" alt=""> | **Event Hub health alerts: know when the Azure pipeline stops** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fmonitoring%2Fpipeline-health-alerts.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fmonitoring%2Fpipeline-health-alerts.createUiDefinition.json) |
| <img src="images/diagrams/azure.sentinel.destination.png" width="180" alt=""> | **Microsoft Sentinel destination, bring your own app registration** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination.createUiDefinition.json) |
| <img src="images/diagrams/azure.sentinel.destination-with-app.png" width="180" alt=""> | **Microsoft Sentinel destination with the app created by a deployment script** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination-with-app.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Fsentinel-destination-with-app.createUiDefinition.json) |
| <img src="images/diagrams/azure.sentinel.destination-graph.png" width="180" alt=""> | **Microsoft Sentinel destination with the app created by the Graph Bicep extension** | Resource group | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/azure.sentinel.destination-graph) |
| <img src="images/diagrams/azure.event-hub.destination.png" width="180" alt=""> | **Event Hub destination that Abstract writes processed events to** | Resource group | [![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Feventhub-destination.azuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2FAbstract-MS-Azure-%2Fmain%2Fsolutions%2Ftemplates%2Fdestinations%2Feventhub-destination.createUiDefinition.json) |
| <img src="images/diagrams/azure.key-vault.role-assignment.png" width="180" alt=""> | **Role assignment on an existing Key Vault** | Resource group | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/azure.key-vault.role-assignment) |
| <img src="images/diagrams/azure.managed-app.png" width="180" alt=""> | **Abstract content pack for Microsoft Sentinel, lab install** | Resource group | [Deploy](https://main.d3lmkfjwtkmxi3.amplifyapp.com/templates/azure.managed-app) |

**Deploy to Azure** opens the portal with the template loaded. The other links open the template in Abstract Cloud Onboarding (sign-in required), which also has a one-click cloud shell option.

## Or from Azure Cloud Shell

```bash
git clone https://github.com/IamABS3C/abstract-azure-templates.git && cd abstract-azure-templates
# Preview first against any existing environment.
az deployment group what-if \
  --resource-group <resource-group> \
  --template-file bicep/source/eventhub-source.bicep \
  --parameters namespaceName=<globally-unique-name>

az deployment group create \
  --resource-group <resource-group> \
  --template-file bicep/source/eventhub-source.bicep \
  --parameters namespaceName=<globally-unique-name> \
               sku=Standard defaultPartitionCount=4 defaultRetentionDays=7 \
               consumerGroupName=abstract

# Read back the outputs the downstream templates need.
az deployment group show -g <resource-group> -n eventhub-source \
  --query properties.outputs.abstractOnboarding.value
```

Each template's parameters, permissions and checks are in the file itself and in `docs/`.
