targetScope = 'subscription'

@minLength(1)
@maxLength(40)
@description('azd environment name; used to name the resource group and resources.')
param environmentName string

@minLength(1)
@description('Region for the app resources.')
param location string

@description('Region for Document Intelligence and Content Understanding. Defaults to location.')
param aiServicesLocation string = ''

@description('Resource ID of the Foundry project created by the foundry layer.')
param foundryProjectId string = ''

@description('Model deployment name in the Foundry project.')
param modelDeploymentName string = ''

@description('OpenAI-compatible v1 base URL for the research agent. Defaults to the Foundry account endpoint.')
param llmEndpoint string = ''

@secure()
@description('API key for the research model endpoint. Leave empty to use the apps managed identity (Entra ID) instead.')
param llmApiKey string = ''

@description('Optional header for llmApiKey when a gateway expects one, such as Ocp-Apim-Subscription-Key. Empty sends Authorization: Bearer.')
param llmApiKeyHeader string = ''
@description('Research model API: chat (default) or responses.')
param llmApi string = ''
@description('Optional research model reasoning effort, for example low.')
param llmReasoningEffort string = ''

@description('Deploy the research workbench (Labs 1 to 4).')
param deployResearch bool = true

@description('Deploy the contract comparison app and extraction services (Labs 6 and 7).')
param deployContracts bool = true

@description('Deploy the finance analysis app (Labs 8 and 9).')
param deployFinance bool = true

@description('Set by azd once each UI service has been deployed.')
param researchUiExists bool = false
param contractsUiExists bool = false
param financeUiExists bool = false

@description('Optional user or group object ID that also receives data-plane roles for local testing.')
param principalId string = ''

@allowed(['User', 'Group', 'ServicePrincipal'])
param principalType string = 'User'

var tags = { 'azd-env-name': environmentName }
var token = toLower(uniqueString(subscription().id, environmentName, location))
var projectSegments = split(foundryProjectId, '/')
var hasFoundry = length(projectSegments) >= 11
var foundryResourceGroup = hasFoundry ? projectSegments[4] : ''
var foundryAccountName = hasFoundry ? projectSegments[8] : ''
var foundryProjectName = hasFoundry ? projectSegments[10] : ''
var foundryProjectEndpoint = hasFoundry
  ? 'https://${foundryAccountName}.services.ai.azure.com/api/projects/${foundryProjectName}'
  : ''
var researchLlmEndpoint = !empty(llmEndpoint)
  ? llmEndpoint
  : (hasFoundry ? 'https://${foundryAccountName}.openai.azure.com/openai/v1/' : '')

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}-apps'
  location: location
  tags: tags
}

module apps 'modules/apps.bicep' = {
  name: 'apps'
  scope: rg
  params: {
    location: location
    aiServicesLocation: empty(aiServicesLocation) ? location : aiServicesLocation
    tags: tags
    token: token
    foundryProjectEndpoint: foundryProjectEndpoint
    modelDeploymentName: modelDeploymentName
    llmEndpoint: researchLlmEndpoint
    llmApiKey: llmApiKey
    llmApiKeyHeader: llmApiKeyHeader
    llmApi: llmApi
    llmReasoningEffort: llmReasoningEffort
    deployResearch: deployResearch
    deployContracts: deployContracts
    deployFinance: deployFinance
    researchUiExists: researchUiExists
    contractsUiExists: contractsUiExists
    financeUiExists: financeUiExists
    principalId: principalId
    principalType: principalType
  }
}

module foundryAccess 'modules/foundry-access.bicep' = if (hasFoundry && (deployContracts || deployFinance || (deployResearch && empty(llmApiKey)))) {
  name: 'foundry-access'
  scope: resourceGroup(foundryResourceGroup)
  params: {
    accountName: foundryAccountName
    principalId: apps.outputs.identityPrincipalId
  }
}

output AZURE_LOCATION string = location
output APPS_RESOURCE_GROUP string = rg.name
output APPS_CONTAINER_REGISTRY_ENDPOINT string = apps.outputs.registryEndpoint
output APPS_IDENTITY_CLIENT_ID string = apps.outputs.identityClientId
output LLM_ENDPOINT string = researchLlmEndpoint
output LLM_MODEL string = modelDeploymentName
output LLM_AUTH string = apps.outputs.llmAuth
output FOUNDRY_PROJECT_ENDPOINT string = foundryProjectEndpoint
output CONTRACTS_AGENT_MODEL string = modelDeploymentName
output FINANCE_AGENT_MODEL string = modelDeploymentName
output DOCUMENTINTELLIGENCE_ENDPOINT string = apps.outputs.documentIntelligenceEndpoint
output CONTENTUNDERSTANDING_ENDPOINT string = apps.outputs.contentUnderstandingEndpoint
output APPS_APPLICATIONINSIGHTS_CONNECTION_STRING string = apps.outputs.appInsightsConnectionString
output RESEARCH_UI_URL string = apps.outputs.researchUrl
output CONTRACTS_UI_URL string = apps.outputs.contractsUrl
output FINANCE_UI_URL string = apps.outputs.financeUrl
