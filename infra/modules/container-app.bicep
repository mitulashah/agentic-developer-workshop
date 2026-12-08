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
          // azd deploy replaces this placeholder with the image built from deploy/apps/Dockerfile.
          image: 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'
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
