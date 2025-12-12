# HuggingFace vLLM Multi-Node Operator

Deploy large language models from Hugging Face using vLLM with multi-node distributed inference on OpenShift.

## Architecture Overview

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'lineColor': '#22d3ee', 'primaryTextColor': '#ffffff'}}}%%
flowchart TB
    subgraph Console["OpenShift Console"]
        subgraph Plugin["HF vLLM Console Plugin"]
            TokenInput["Paste HF Token"]
            LoadModels["Load Models from HF API"]
            ModelSelect["Select Model Dropdown"]
            DeployBtn["Deploy Button"]
            StatusCards["Live Status Cards"]
        end
    end

    subgraph HF["Hugging Face"]
        HFAPI["HF API\n/api/whoami\n/api/models"]
    end

    subgraph K8s["Kubernetes Resources"]
        Secret["Secret\n(HF Token)"]
        CR["HuggingFaceVLLMMultiNode CR"]
    end

    subgraph Operator["HF vLLM Operator"]
        Reconcile["Reconciliation Loop"]
    end

    subgraph Resources["Managed Resources"]
        PVC["PVC\n(Model Weights)"]
        Job["Download Job\n(huggingface-cli)"]
        Runtime["ServingRuntime\n(vLLM Config)"]
        ISVC["InferenceService\n(KServe)"]
        Route["Route\n(External Access)"]
    end

    subgraph GPU["GPU Worker Nodes"]
        Head["Head Node\n(vLLM + GPU)"]
        Worker1["Worker Node 1\n(vLLM + GPU)"]
        WorkerN["Worker Node N\n(vLLM + GPU)"]
        SharedPVC["Shared PVC\n(ReadWriteMany)"]
    end

    subgraph Client["External Clients"]
        API["REST API\n/v1/chat/completions"]
    end

    TokenInput --> LoadModels
    LoadModels -->|Fetch user models| HFAPI
    HFAPI -->|Model list| ModelSelect
    ModelSelect --> DeployBtn
    DeployBtn -->|Creates| Secret
    DeployBtn -->|Creates| CR
    StatusCards -->|Watches| CR

    CR -->|Watches| Operator
    Operator -->|Creates| PVC
    Operator -->|Creates| Job
    Operator -->|Creates| Runtime
    Operator -->|Creates| ISVC
    Operator -->|Creates| Route

    Job -->|Downloads to| PVC
    Runtime -->|Configures| ISVC
    ISVC -->|Deploys| Head
    ISVC -->|Deploys| Worker1
    ISVC -->|Deploys| WorkerN

    Head <-->|Ray Cluster| Worker1
    Head <-->|Ray Cluster| WorkerN
    Head --- SharedPVC
    Worker1 --- SharedPVC
    WorkerN --- SharedPVC

    API -->|HTTPS| Route
    Route -->|Traffic| Head

    style Console fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Plugin fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style TokenInput fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style LoadModels fill:#7c3aed,stroke:#a78bfa,color:#ffffff
    style ModelSelect fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style DeployBtn fill:#15803d,stroke:#4ade80,color:#ffffff
    style StatusCards fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style HF fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style HFAPI fill:#ea580c,stroke:#fb923c,color:#ffffff
    style K8s fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Secret fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style CR fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style Operator fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Reconcile fill:#7c3aed,stroke:#a78bfa,color:#ffffff
    style Resources fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style PVC fill:#15803d,stroke:#4ade80,color:#ffffff
    style Job fill:#15803d,stroke:#4ade80,color:#ffffff
    style Runtime fill:#15803d,stroke:#4ade80,color:#ffffff
    style ISVC fill:#15803d,stroke:#4ade80,color:#ffffff
    style Route fill:#15803d,stroke:#4ade80,color:#ffffff
    style GPU fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Head fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style Worker1 fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style WorkerN fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style SharedPVC fill:#6b21a8,stroke:#a78bfa,color:#ffffff
    style Client fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style API fill:#ea580c,stroke:#fb923c,color:#ffffff
```

## Operator Lifecycle & Cleanup

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'lineColor': '#22d3ee', 'primaryTextColor': '#ffffff'}}}%%
flowchart TB
    subgraph OLM["OLM (Operator Lifecycle Manager)"]
        Cat["CatalogSource"]
        Sub["Subscription"]
        CSV["ClusterServiceVersion"]
    end

    subgraph Deployed["Deployed by CSV"]
        OpDep["Operator Deployment"]
        SA["ServiceAccount"]
        CRole["ClusterRole"]
        CRB["ClusterRoleBinding"]
    end

    subgraph PluginRes["Console Plugin Resources"]
        PluginDep["Plugin Deployment"]
        PluginSvc["Plugin Service"]
        PluginRoute["Plugin Route"]
        PluginCR["ConsolePlugin CR"]
    end

    Cat --> Sub
    Sub --> CSV
    CSV -->|Deploys| OpDep
    CSV -->|Creates| SA
    CSV -->|Creates| CRole
    CSV -->|Creates| CRB

    OpDep -->|ownerRef| PluginDep
    OpDep -->|ownerRef| PluginSvc
    OpDep -->|ownerRef| PluginRoute
    CRole -->|ownerRef| PluginCR

    style OLM fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Cat fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style Sub fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style CSV fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style Deployed fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style OpDep fill:#2563eb,stroke:#60a5fa,color:#ffffff
    style SA fill:#15803d,stroke:#4ade80,color:#ffffff
    style CRole fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style CRB fill:#15803d,stroke:#4ade80,color:#ffffff
    style PluginRes fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style PluginDep fill:#2563eb,stroke:#60a5fa,color:#ffffff
    style PluginSvc fill:#2563eb,stroke:#60a5fa,color:#ffffff
    style PluginRoute fill:#2563eb,stroke:#60a5fa,color:#ffffff
    style PluginCR fill:#9333ea,stroke:#a78bfa,color:#ffffff
```

**Automatic Cleanup on Uninstall:**
- When OLM deletes the CSV, it deletes the Operator Deployment → Kubernetes GC deletes Plugin Deployment, Service, Route
- When OLM deletes the ClusterRole → Kubernetes GC deletes the ConsolePlugin CR

## Deployment Flow

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': { 'primaryColor': '#7b2cbf', 'primaryTextColor': '#ffffff', 'primaryBorderColor': '#9333ea', 'lineColor': '#a855f7', 'secondaryColor': '#1e5128', 'tertiaryColor': '#0f3460', 'background': '#1a1a2e', 'mainBkg': '#16213e', 'secondBkg': '#0f3460', 'actorBkg': '#533483', 'actorTextColor': '#ffffff', 'actorLineColor': '#a855f7', 'signalColor': '#ffffff', 'signalTextColor': '#1a1a2e'}}}%%
sequenceDiagram
    participant User
    participant Console as OpenShift Console
    participant Plugin as Console Plugin
    participant K8s as Kubernetes API
    participant Op as Operator
    participant HF as Hugging Face
    participant KServe

    User->>Console: Navigate to Operator
    Console->>Plugin: Load Plugin UI
    User->>Plugin: Fill model form & submit
    Plugin->>K8s: Create HuggingFaceVLLMMultiNode CR

    K8s->>Op: CR Created Event
    Op->>K8s: Create PVC
    Op->>K8s: Create Download Job
    Op->>K8s: Update status: DownloadingModel

    K8s->>HF: Download model weights
    HF-->>K8s: Model files

    Op->>K8s: Create ServingRuntime
    Op->>K8s: Update status: CreatingRuntime

    Op->>K8s: Create InferenceService
    Op->>K8s: Update status: DeployingInferenceService

    KServe->>K8s: Deploy vLLM pods
    K8s-->>KServe: Pods Ready

    Op->>K8s: Create external Route
    Op->>K8s: Update status: Ready + endpoint

    Plugin->>K8s: Poll CR status
    K8s-->>Plugin: Status updates
    Plugin->>Console: Display endpoint
```

## Deployment Phases

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': { 'primaryColor': '#7b2cbf', 'primaryTextColor': '#ffffff', 'primaryBorderColor': '#9333ea', 'lineColor': '#a855f7', 'background': '#1a1a2e'}}}%%
stateDiagram-v2
    [*] --> Pending: CR Created
    Pending --> DownloadingModel: Start download job
    DownloadingModel --> CreatingRuntime: Download complete
    CreatingRuntime --> DeployingInferenceService: Runtime created
    DeployingInferenceService --> Ready: InferenceService ready

    DownloadingModel --> Error: Download failed
    CreatingRuntime --> Error: Runtime creation failed
    DeployingInferenceService --> Error: Deployment failed

    Error --> [*]: Delete CR
    Ready --> [*]: Delete CR
```

## Prerequisites

- OpenShift 4.12+
- OpenShift AI (RHOAI) or KServe installed
- GPU nodes with NVIDIA GPUs
- Storage class supporting ReadWriteMany (RWX) access mode (e.g., ODF/CephFS)
- Hugging Face account with API token

## Installation

### Step 1: Add the Catalog Source

```bash
cat <<EOF | oc apply -f -
apiVersion: operators.coreos.com/v1alpha1
kind: CatalogSource
metadata:
  name: hf-vllm-multinode-catalog
  namespace: openshift-marketplace
spec:
  displayName: HF vLLM Multi-Node
  publisher: Dean Peterson
  sourceType: grpc
  image: quay.io/dpeterso/hf-vllm-multinode-catalog:latest
  updateStrategy:
    registryPoll:
      interval: 30m
EOF
```

### Step 2: Install via OperatorHub

1. Open the OpenShift Console
2. Navigate to **Operators → OperatorHub**
3. Search for "HuggingFace vLLM"
4. Click **Install**
5. Choose installation mode:
   - **All namespaces** - Operator watches all namespaces
   - **Specific namespace** - Operator watches only selected namespace
6. Click **Install**

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'lineColor': '#22d3ee', 'primaryTextColor': '#ffffff'}}}%%
flowchart LR
    A[OperatorHub] --> B[Search 'HuggingFace']
    B --> C[Click Install]
    C --> D{Choose Mode}
    D -->|All Namespaces| E[openshift-operators]
    D -->|Single Namespace| F[Your Namespace]
    E --> G[Install]
    F --> G

    style A fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style B fill:#1e293b,stroke:#38bdf8,color:#ffffff
    style C fill:#15803d,stroke:#4ade80,color:#ffffff
    style D fill:#7c3aed,stroke:#a78bfa,color:#ffffff
    style E fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style F fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style G fill:#15803d,stroke:#4ade80,color:#ffffff
```

### Step 3: Deploy a Model Using the Console Plugin (Recommended)

The operator includes a custom console plugin with a streamlined UI that makes deployment easy:

1. Navigate to the **HF vLLM Multi-Node** page in the OpenShift Console navigation menu
2. Select your target **Namespace** from the dropdown
3. **Paste your Hugging Face token** - the plugin securely creates a Kubernetes Secret for you
4. Click **"Load models from Hugging Face"** - the plugin automatically fetches all models from your HF account
5. **Select a model** from the dropdown (shows model name, private/public status, and download counts)
6. Configure deployment settings:
   - **PVC Size**: Storage for model weights (e.g., `80Gi`)
   - **Storage Class**: Your RWX storage class
   - **Pipeline Parallel Size**: Number of nodes (e.g., `2`)
   - **Tensor Parallel Size**: GPUs per node (e.g., `1`)
7. Click **"Deploy model"**

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'lineColor': '#22d3ee', 'primaryTextColor': '#ffffff'}}}%%
flowchart LR
    subgraph Plugin["Console Plugin UI"]
        A[Select Namespace] --> B[Paste HF Token]
        B --> C[Load Models]
        C --> D[Select Model from Dropdown]
        D --> E[Configure Settings]
        E --> F[Deploy]
    end

    subgraph Auto["Automatic Actions"]
        F --> G[Create Secret]
        G --> H[Create CR]
        H --> I[Operator Reconciles]
    end

    style Plugin fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style A fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style B fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style C fill:#7c3aed,stroke:#a78bfa,color:#ffffff
    style D fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style E fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style F fill:#15803d,stroke:#4ade80,color:#ffffff
    style Auto fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style G fill:#1e293b,stroke:#38bdf8,color:#ffffff
    style H fill:#1e293b,stroke:#38bdf8,color:#ffffff
    style I fill:#1e293b,stroke:#38bdf8,color:#ffffff
```

#### Plugin Features

| Feature | Description |
|---------|-------------|
| **Token Management** | Paste your HF token directly - plugin creates/updates the Secret automatically |
| **Dynamic Model List** | Fetches models from your Hugging Face account via API |
| **Model Filtering** | Search/filter through your models with typeahead |
| **Private Model Support** | Shows which models are private vs public |
| **Live Status Monitoring** | Real-time status updates for all deployments |
| **Deployment Cards** | Visual cards showing phase, endpoint, and configuration |
| **One-Click Delete** | Delete deployments directly from the UI |

#### Monitoring Deployments

The plugin's **"Deployed Instances"** section shows all your deployments with:
- **Phase status** (color-coded: Pending → Downloading → Creating → Deploying → Ready)
- **Model ID** being served
- **Live endpoint URL** (clickable link when ready)
- **Parallelism settings** (tensor and pipeline)
- **Storage configuration**

### Alternative: Deploy Using YAML

If you prefer to use YAML directly or need to automate deployments:

**Step 1: Create the Hugging Face Token Secret**

```bash
oc create secret generic hf-token-secret \
  --from-literal=token=hf_xxxxxxxxxxxxxxxxx \
  -n <your-namespace>
```

**Step 2: Create the HuggingFaceVLLMMultiNode CR**

```yaml
apiVersion: ai.dean.dev/v1alpha1
kind: HuggingFaceVLLMMultiNode
metadata:
  name: llama-3-8b
  namespace: <your-namespace>
spec:
  modelId: meta-llama/Llama-3.1-8B-Instruct
  storageClassName: ocs-storagecluster-cephfs
  pvcSize: 80Gi
  hfSecretRef: hf-token-secret
  tensorParallelSize: 1
  pipelineParallelSize: 2
```

## Multi-Node Architecture

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'lineColor': '#22d3ee', 'primaryTextColor': '#ffffff'}}}%%
flowchart TB
    subgraph Cluster["OpenShift Cluster"]
        subgraph Node1["GPU Node 1"]
            Head["vLLM Head Pod\n(Layers 0-15)"]
            GPU1["NVIDIA GPU"]
            Head --- GPU1
        end

        subgraph Node2["GPU Node 2"]
            Worker["vLLM Worker Pod\n(Layers 16-31)"]
            GPU2["NVIDIA GPU"]
            Worker --- GPU2
        end

        subgraph Storage["Shared Storage"]
            PVC["PVC (CephFS/NFS)\nModel Weights\nReadWriteMany"]
        end

        Ray["Ray Cluster\n(Pipeline Parallelism)"]
    end

    Head <-->|"Tensor transfer"| Ray
    Worker <-->|"Tensor transfer"| Ray
    Head ---|Mount| PVC
    Worker ---|Mount| PVC

    Client["Client Request"] -->|"/v1/chat/completions"| Head
    Head -->|"Forward layers 16+"| Worker
    Worker -->|"Return output"| Head
    Head -->|"Response"| Client

    style Cluster fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Node1 fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Node2 fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style Head fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style Worker fill:#9333ea,stroke:#a78bfa,color:#ffffff
    style GPU1 fill:#15803d,stroke:#4ade80,color:#ffffff
    style GPU2 fill:#15803d,stroke:#4ade80,color:#ffffff
    style Storage fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    style PVC fill:#0369a1,stroke:#38bdf8,color:#ffffff
    style Ray fill:#7c3aed,stroke:#a78bfa,color:#ffffff
    style Client fill:#ea580c,stroke:#fb923c,color:#ffffff
```

**How Multi-Node Inference Works:**
1. Large models are split across multiple nodes using **pipeline parallelism**
2. Each node processes a subset of model layers
3. Intermediate tensors are passed between nodes via Ray
4. All nodes share the same model weights via RWX storage

## Accessing the Model

Once the status shows `Ready`, you can access the model via the endpoint shown in the status:

```bash
# Get the endpoint
oc get hf-vllm llama-3-8b -o jsonpath='{.status.endpoint}'

# Test with curl (OpenAI-compatible API)
curl -X POST https://<endpoint>/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "meta-llama/Llama-3.1-8B-Instruct",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

## Configuration Options

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `modelId` | string | Yes | - | Hugging Face model ID |
| `modelRevision` | string | No | `main` | Model revision/branch |
| `storageClassName` | string | Yes | - | Storage class for model PVC |
| `pvcSize` | string | Yes | - | Size of PVC (e.g., `80Gi`) |
| `hfSecretRef` | string | Yes | - | Name of secret with HF token |
| `tensorParallelSize` | int | No | `1` | GPUs per node |
| `pipelineParallelSize` | int | No | `2` | Number of nodes |
| `gpuResource` | string | No | `nvidia.com/gpu` | GPU resource name |
| `runtimeName` | string | No | `vllm-multinode-runtime` | ServingRuntime name |
| `inferenceServiceName` | string | No | CR name | Custom InferenceService name |

## Uninstallation

### Remove Model Deployments

```bash
oc delete hf-vllm --all -n <namespace>
```

### Uninstall Operator

1. Navigate to **Operators → Installed Operators**
2. Find **HuggingFace vLLM Multi-Node Operator**
3. Click the actions menu (⋮) → **Uninstall Operator**

The console plugin and all operator resources are automatically cleaned up via Kubernetes garbage collection.

## Troubleshooting

### Check Operator Logs

```bash
oc logs -n <operator-namespace> deployment/hf-vllm-operator
```

### Check Model Download Job

```bash
oc logs -n <namespace> job/download-<model-name>
```

### Check InferenceService Status

```bash
oc get inferenceservice -n <namespace>
oc describe inferenceservice <name> -n <namespace>
```

### Common Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| Download job fails | Invalid HF token or model access | Verify token and model access rights |
| PVC pending | Storage class not available | Check storage class exists and supports RWX |
| Pods not scheduling | No GPU nodes available | Verify GPU nodes are ready and have capacity |
| InferenceService not ready | KServe not configured | Ensure OpenShift AI/KServe is installed |

## Development

### Building from Source

```bash
# Build operator image
podman build -t quay.io/<user>/hf-vllm-multinode-operator:v0.1.0 .

# Build bundle
cd bundle && podman build -t quay.io/<user>/hf-vllm-multinode-bundle:v0.1.0 .

# Build catalog
cd catalog && podman build -t quay.io/<user>/hf-vllm-multinode-catalog:latest .

# Push all images
podman push quay.io/<user>/hf-vllm-multinode-operator:v0.1.0
podman push quay.io/<user>/hf-vllm-multinode-bundle:v0.1.0
podman push quay.io/<user>/hf-vllm-multinode-catalog:latest
```

### Project Structure

```
multi-node-openshift-plugin/
├── operator.py              # Main operator logic (Kopf framework)
├── Dockerfile               # Operator container image
├── requirements.txt         # Python dependencies
├── bundle/
│   ├── Dockerfile           # OLM bundle image
│   ├── manifests/
│   │   ├── huggingface-vllm-multinode-operator.clusterserviceversion.yaml
│   │   └── huggingfacevllmmultinodes.ai.dean.dev.crd.yaml
│   └── metadata/
│       └── annotations.yaml
├── catalog/
│   ├── Dockerfile           # OLM catalog image
│   ├── catalog.yaml         # FBC (File-Based Catalog)
│   └── catalog-source.yaml  # CatalogSource for cluster
└── console-plugin/          # OpenShift Console dynamic plugin
    ├── src/
    └── package.json
```

## License

Apache License 2.0
