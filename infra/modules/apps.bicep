param location string
param aiServicesLocation string
param tags object
param token string
param foundryProjectEndpoint string
param modelDeploymentName string
param llmEndpoint string
@secure()
param llmApiKey string
param llmApiKeyHeader string = ''
param llmApi string = ''
param llmReasoningEffort string = ''
param deployResearch bool
param deployContracts bool
param deployFinance bool
param researchUiExists bool = false
param contractsUiExists bool = false
param financeUiExists bool = false
param principalId string
param principalType string

var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var hasLlmKey = !empty(llmApiKey)

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-lab-${token}'
  location: location
  tags: tags
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-lab-${token}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-lab-${token}'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
    DisableLocalAuth: false
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'crlab${token}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: false
  }
}

resource registryPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, acrPullRole)
  scope: registry
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: 'cae-lab-${token}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

module extraction 'extraction.bicep' = if (deployContracts) {
  name: 'extraction'
  params: {
    location: aiServicesLocation
    tags: tags
    token: token
    identityPrincipalId: identity.properties.principalId
    principalId: principalId
    principalType: principalType
  }
}

var commonEnv = [
  { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsights.properties.ConnectionString }
]

var researchEnv = concat(
  commonEnv,
  [
    { name: 'LLM_ENDPOINT', value: llmEndpoint }
    { name: 'LLM_MODEL', value: modelDeploymentName }
    { name: 'LLM_AUTH', value: hasLlmKey ? 'key' : 'entra' }
  ],
  hasLlmKey ? [{ name: 'LLM_API_KEY', secretRef: 'llm-api-key' }] : [],
  hasLlmKey && !empty(llmApiKeyHeader) ? [{ name: 'LLM_API_KEY_HEADER', value: llmApiKeyHeader }] : [],
  !empty(llmApi) ? [{ name: 'LLM_API', value: llmApi }] : [],
  !empty(llmReasoningEffort) ? [{ name: 'LLM_REASONING_EFFORT', value: llmReasoningEffort }] : []
)

var contractsEnv = concat(commonEnv, [
  { name: 'CONTRACTS_EXTRACTOR', value: 'local' }
  { name: 'DOCUMENTINTELLIGENCE_ENDPOINT', value: deployContracts ? extraction!.outputs.documentIntelligenceEndpoint : '' }
  { name: 'CONTENTUNDERSTANDING_ENDPOINT', value: deployContracts ? extraction!.outputs.contentUnderstandingEndpoint : '' }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
  { name: 'CONTRACTS_AGENT_MODEL', value: modelDeploymentName }
])

var financeEnv = concat(commonEnv, [
  { name: 'FINANCE_SOURCE', value: 'excel' }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
  { name: 'FINANCE_AGENT_MODEL', value: modelDeploymentName }
])

module researchApp 'container-app.bicep' = if (deployResearch) {
  name: 'research-ui'
  dependsOn: [registryPull]
  params: {
    name: 'ca-research-${token}'
    serviceName: 'research-ui'
    exists: researchUiExists
    location: location
    tags: tags
    environmentId: environment.id
    identityId: identity.id
    registryServer: registry.properties.loginServer
    env: researchEnv
    secretName: 'llm-api-key'
    secretValue: llmApiKey
  }
}

module contractsApp 'container-app.bicep' = if (deployContracts) {
  name: 'contracts-ui'
  dependsOn: [registryPull]
  params: {
    name: 'ca-contracts-${token}'
    serviceName: 'contracts-ui'
    exists: contractsUiExists
    location: location
    tags: tags
    environmentId: environment.id
    identityId: identity.id
    registryServer: registry.properties.loginServer
    env: contractsEnv
  }
}

module financeApp 'container-app.bicep' = if (deployFinance) {
  name: 'finance-ui'
  dependsOn: [registryPull]
  params: {
    name: 'ca-finance-${token}'
    serviceName: 'finance-ui'
    exists: financeUiExists
    location: location
    tags: tags
    environmentId: environment.id
    identityId: identity.id
    registryServer: registry.properties.loginServer
    env: financeEnv
  }
}

output identityPrincipalId string = identity.properties.principalId
output identityClientId string = identity.properties.clientId
output registryEndpoint string = registry.properties.loginServer
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output documentIntelligenceEndpoint string = deployContracts ? extraction!.outputs.documentIntelligenceEndpoint : ''
output contentUnderstandingEndpoint string = deployContracts ? extraction!.outputs.contentUnderstandingEndpoint : ''
output researchUrl string = deployResearch ? researchApp!.outputs.url : ''
output contractsUrl string = deployContracts ? contractsApp!.outputs.url : ''
output financeUrl string = deployFinance ? financeApp!.outputs.url : ''
output llmAuth string = hasLlmKey ? 'key' : 'entra'
