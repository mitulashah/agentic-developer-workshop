param name string
param serviceName string
param location string
param tags object
param environmentId string
param identityId string
param registryServer string
param env array
@secure()
param secretValue string = ''
param secretName string = ''
param targetPort int = 8501
@description('True when azd has already deployed this service; keeps its current image.')
param exists bool = false

resource existingApp 'Microsoft.App/containerApps@2025-01-01' existing = if (exists) {
  name: name
}

resource app 'Microsoft.App/containerApps@2025-01-01' = {
  name: name
  location: location
  tags: union(tags, { 'azd-service-name': serviceName })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    managedEnvironmentId: environmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: targetPort
        transport: 'auto'
        allowInsecure: false
        stickySessions: { affinity: 'sticky' }
      }
      registries: [
        {
          server: registryServer
          identity: identityId
        }
      ]
      secrets: empty(secretValue) ? [] : [{ name: secretName, value: secretValue }]
    }
    template: {
      containers: [
        {
          name: 'app'
          // azd deploy replaces the placeholder; reprovisioning keeps the deployed image.
          image: exists
            ? existingApp!.properties.template.containers[0].image
            : 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'
          env: concat(env, [{ name: 'PORT', value: string(targetPort) }])
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}

output url string = 'https://${app.properties.configuration.ingress.fqdn}'
