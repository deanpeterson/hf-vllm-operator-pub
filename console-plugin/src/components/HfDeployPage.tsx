import React, { useCallback, useMemo, useState } from "react";
import {
  Alert,
  AlertVariant,
  Button,
  Card,
  CardBody,
  CardTitle,
  DescriptionList,
  DescriptionListDescription,
  DescriptionListGroup,
  DescriptionListTerm,
  Divider,
  Flex,
  FlexItem,
  Form,
  FormGroup,
  Label,
  MenuToggle,
  MenuToggleElement,
  Page,
  PageSection,
  PageSectionVariants,
  Select,
  SelectList,
  SelectOption,
  Spinner,
  TextArea,
  TextInput,
  TextInputGroup,
  TextInputGroupMain,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";
import { TrashIcon, SyncIcon } from "@patternfly/react-icons";
import {
  k8sCreate,
  k8sDelete,
  k8sPatch,
  useK8sWatchResource,
  K8sResourceCommon,
} from "@openshift-console/dynamic-plugin-sdk";

type HuggingFaceModel = {
  id: string;
  likes?: number;
  downloads?: number;
  sha?: string;
  private?: boolean;
  lastModified?: string;
};

interface HfVLLMStatus {
  phase?: "Pending" | "DownloadingModel" | "CreatingRuntime" | "DeployingInferenceService" | "Ready" | "Error";
  message?: string;
  inferenceServiceReady?: boolean;
  endpoint?: string;
}

interface HfVLLMSpec {
  modelId: string;
  storageClassName: string;
  pvcSize: string;
  hfSecretRef: string;
  inferenceServiceName?: string;
  tensorParallelSize?: number;
  pipelineParallelSize?: number;
  runtimeName?: string;
}

interface HfVLLMResource extends K8sResourceCommon {
  spec: HfVLLMSpec;
  status?: HfVLLMStatus;
}

interface NamespaceResource extends K8sResourceCommon {
  metadata: {
    name: string;
    uid?: string;
    labels?: Record<string, string>;
  };
}

const secretModel = {
  apiVersion: "v1",
  kind: "Secret",
  plural: "secrets",
  namespaced: true,
};

const namespaceModel = {
  apiGroup: "",
  apiVersion: "v1",
  kind: "Namespace",
  plural: "namespaces",
};

const hfCrdModel = {
  apiGroup: "ai.dean.dev",
  apiVersion: "v1alpha1",
  kind: "HuggingFaceVLLMMultiNode",
  plural: "huggingfacevllmmultinodes",
  namespaced: true,
};

const defaultNamespace = "kserve-demo";

const phaseColors: Record<string, "blue" | "green" | "orange" | "red" | "grey"> = {
  Pending: "grey",
  DownloadingModel: "blue",
  CreatingRuntime: "blue",
  DeployingInferenceService: "orange",
  Ready: "green",
  Error: "red",
};

const HfDeployPage: React.FC = () => {
  const [namespace, setNamespace] = useState(defaultNamespace);
  const [namespaceOpen, setNamespaceOpen] = useState(false);
  const [namespaceFilter, setNamespaceFilter] = useState("");
  const [secretName, setSecretName] = useState("hf-token");
  const [token, setToken] = useState("");
  const [modelId, setModelId] = useState("");
  const [models, setModels] = useState<HuggingFaceModel[]>([]);
  const [modelsOpen, setModelsOpen] = useState(false);
  const [modelFilter, setModelFilter] = useState("");
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelError, setModelError] = useState<string>();

  const [inferenceName, setInferenceName] = useState("");
  const [pvcSize, setPvcSize] = useState("80Gi");
  const [storageClassName, setStorageClassName] = useState("ocs-storagecluster-ceph-rbd");
  const [tensorParallelSize, setTensorParallelSize] = useState(1);
  const [pipelineParallelSize, setPipelineParallelSize] = useState(2);
  const [runtimeName, setRuntimeName] = useState("vllm-multinode-runtime");

  const [submitMessage, setSubmitMessage] = useState<string>();
  const [submitVariant, setSubmitVariant] = useState<AlertVariant>(AlertVariant.default);
  const [submitting, setSubmitting] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);

  // Watch all namespaces
  const [namespaces, namespacesLoaded] = useK8sWatchResource<NamespaceResource[]>({
    groupVersionKind: {
      group: "",
      version: "v1",
      kind: "Namespace",
    },
    isList: true,
  });

  // Watch HuggingFaceVLLMMultiNode CRs across all namespaces
  const [hfInstances, hfInstancesLoaded] = useK8sWatchResource<HfVLLMResource[]>({
    groupVersionKind: {
      group: "ai.dean.dev",
      version: "v1alpha1",
      kind: "HuggingFaceVLLMMultiNode",
    },
    isList: true,
  });

  const sortedNamespaces = useMemo(() => {
    if (!namespaces) return [];
    return [...namespaces]
      .map((ns) => ns.metadata.name)
      .filter((name) => !name.startsWith("openshift-") && !name.startsWith("kube-"))
      .sort();
  }, [namespaces]);

  const filteredInstances = useMemo(() => {
    if (!hfInstances) return [];
    return hfInstances.filter((instance) => !namespace || instance.metadata?.namespace === namespace);
  }, [hfInstances, namespace]);

  const prettyModelOptions = useMemo(
    () =>
      models.map((m) => ({
        id: m.id,
        label: `${m.id}${m.private ? " (private)" : ""}`,
        description: m.downloads ? `${m.downloads} downloads` : undefined,
      })),
    [models],
  );

  const inferName = useMemo(() => {
    if (inferenceName) {
      return inferenceName;
    }
    const last = modelId.includes("/") ? modelId.split("/").pop() : modelId;
    return last || "hf-vllm-model";
  }, [inferenceName, modelId]);

  const loadModels = useCallback(async () => {
    setLoadingModels(true);
    setModelError(undefined);
    try {
      const headers: Record<string, string> = {};
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }

      const whoResp = await fetch("https://huggingface.co/api/whoami-v2", { headers });
      if (!whoResp.ok) {
        throw new Error("Failed to identify Hugging Face user (check token)");
      }
      const whoJson = await whoResp.json();
      const username = whoJson?.name || whoJson?.user || whoJson?.displayName;
      if (!username) {
        throw new Error("Could not determine Hugging Face account");
      }

      const modelsResp = await fetch(
        `https://huggingface.co/api/models?owner=${encodeURIComponent(username)}&full=true&limit=50`,
        { headers },
      );
      if (!modelsResp.ok) {
        throw new Error("Failed to fetch models (token may lack access)");
      }
      const json = await modelsResp.json();
      setModels(json as HuggingFaceModel[]);
      if (json.length > 0) {
        setModelId((json[0] as HuggingFaceModel).id);
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Unknown error while fetching models";
      setModelError(message);
    } finally {
      setLoadingModels(false);
    }
  }, [token]);

  const ensureSecret = useCallback(async () => {
    const body = {
      apiVersion: "v1",
      kind: "Secret",
      metadata: {
        name: secretName,
        namespace,
      },
      type: "Opaque",
      stringData: {
        token,
      },
    };

    try {
      await k8sCreate({ model: secretModel as any, data: body });
      return `Created secret ${secretName}`;
    } catch (err: any) {
      const status = err?.response?.status || err?.status;
      if (status === 409) {
        await k8sPatch({
          model: secretModel as any,
          resource: { metadata: { name: secretName, namespace } },
          data: [
            { op: "replace", path: "/stringData", value: { token } },
            { op: "replace", path: "/type", value: "Opaque" },
          ],
        });
        return `Updated existing secret ${secretName}`;
      }
      throw err;
    }
  }, [namespace, secretName, token]);

  const createCrd = useCallback(async () => {
    const body = {
      apiVersion: `${hfCrdModel.apiGroup}/${hfCrdModel.apiVersion}`,
      kind: hfCrdModel.kind,
      metadata: {
        name: inferName,
        namespace,
      },
      spec: {
        modelId,
        storageClassName,
        pvcSize,
        hfSecretRef: secretName,
        inferenceServiceName: inferName,
        tensorParallelSize,
        pipelineParallelSize,
        runtimeName,
      },
    };

    await k8sCreate({ model: hfCrdModel as any, data: body });
    return `Created CR ${inferName}`;
  }, [
    inferName,
    modelId,
    namespace,
    pipelineParallelSize,
    pvcSize,
    runtimeName,
    secretName,
    storageClassName,
    tensorParallelSize,
  ]);

  const handleSubmit = useCallback(async () => {
    setSubmitting(true);
    setSubmitMessage(undefined);
    try {
      if (!token) {
        throw new Error("Hugging Face token is required to create the Secret");
      }
      if (!modelId) {
        throw new Error("Model is required");
      }
      const secretMsg = await ensureSecret();
      const crMsg = await createCrd();
      setSubmitVariant(AlertVariant.success);
      setSubmitMessage(`${secretMsg}. ${crMsg}.`);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Failed to submit resources";
      setSubmitVariant(AlertVariant.danger);
      setSubmitMessage(message);
    } finally {
      setSubmitting(false);
    }
  }, [createCrd, ensureSecret, modelId, token]);

  const handleDelete = useCallback(async (instance: HfVLLMResource) => {
    const name = instance.metadata?.name;
    const ns = instance.metadata?.namespace;
    if (!name || !ns) return;

    const confirmed = window.confirm(
      `Are you sure you want to delete "${name}" in namespace "${ns}"? This will also remove the associated InferenceService.`
    );
    if (!confirmed) return;

    setDeleting(name);
    try {
      await k8sDelete({
        model: hfCrdModel as any,
        resource: {
          metadata: {
            name,
            namespace: ns,
          },
        },
      });
      setSubmitVariant(AlertVariant.success);
      setSubmitMessage(`Successfully deleted ${name}`);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Failed to delete resource";
      setSubmitVariant(AlertVariant.danger);
      setSubmitMessage(message);
    } finally {
      setDeleting(null);
    }
  }, []);

  return (
    <Page>
      <PageSection variant={PageSectionVariants.light}>
        <Title headingLevel="h1">Deploy Hugging Face vLLM (multinode)</Title>
        <p style={{ marginTop: 8 }}>
          Provide your Hugging Face token, pick a model, and we will create the Secret and
          HuggingFaceVLLMMultiNode custom resource for you.
        </p>
      </PageSection>

      <PageSection variant={PageSectionVariants.default}>
        <Form isWidthLimited>
          <FormGroup label="Namespace" isRequired fieldId="namespace">
            {namespacesLoaded ? (
              <Select
                id="namespace-select"
                isOpen={namespaceOpen}
                selected={namespace}
                onSelect={(_event, value) => {
                  setNamespace(value as string);
                  setNamespaceOpen(false);
                  setNamespaceFilter("");
                }}
                onOpenChange={(isOpen) => {
                  setNamespaceOpen(isOpen);
                  if (!isOpen) setNamespaceFilter("");
                }}
                toggle={(toggleRef: React.Ref<MenuToggleElement>) => (
                  <MenuToggle
                    ref={toggleRef}
                    onClick={() => setNamespaceOpen(!namespaceOpen)}
                    isExpanded={namespaceOpen}
                    style={{ width: "100%" }}
                  >
                    {namespace || "Select a namespace"}
                  </MenuToggle>
                )}
              >
                <TextInputGroup>
                  <TextInputGroupMain
                    value={namespaceFilter}
                    onChange={(_event, value) => setNamespaceFilter(value)}
                    placeholder="Filter namespaces..."
                    autoFocus
                  />
                </TextInputGroup>
                <Divider />
                <SelectList>
                  {sortedNamespaces
                    .filter((ns) => !namespaceFilter || ns.toLowerCase().includes(namespaceFilter.toLowerCase()))
                    .map((ns) => (
                      <SelectOption key={ns} value={ns}>
                        {ns}
                      </SelectOption>
                    ))}
                </SelectList>
              </Select>
            ) : (
              <Flex>
                <FlexItem>
                  <Spinner size="md" />
                </FlexItem>
                <FlexItem>Loading namespaces...</FlexItem>
              </Flex>
            )}
          </FormGroup>

          <Title headingLevel="h2" size="xl" style={{ marginTop: 16 }}>
            Hugging Face token
          </Title>
          <FormGroup label="Secret name" fieldId="secret-name" helperText="Secret key is always 'token'">
            <TextInput
              id="secret-name"
              value={secretName}
              onChange={(_, value) => setSecretName(value)}
            />
          </FormGroup>
          <FormGroup label="Token" isRequired fieldId="token" helperText="Your token stays in a Secret in-cluster">
            <TextArea
              id="token"
              value={token}
              onChange={(_, value) => setToken(value)}
              resizeOrientation="vertical"
              rows={2}
            />
          </FormGroup>

          <Title headingLevel="h2" size="xl" style={{ marginTop: 16 }}>
            Model selection
          </Title>
          <Toolbar style={{ paddingLeft: 0 }}>
            <ToolbarContent>
              <ToolbarItem>
                <Button variant="secondary" onClick={loadModels} isDisabled={loadingModels}>
                  {loadingModels ? "Loading models..." : "Load models from Hugging Face"}
                </Button>
              </ToolbarItem>
            </ToolbarContent>
          </Toolbar>
          {modelError && (
            <Alert isInline variant={AlertVariant.danger} title="Could not load models">
              {modelError}
            </Alert>
          )}
          {prettyModelOptions.length > 0 && (
            <FormGroup label="Models in your account" fieldId="model-select">
              <Select
                id="model-select"
                isOpen={modelsOpen}
                selected={modelId}
                onSelect={(_event, value) => {
                  setModelId(value as string);
                  setModelsOpen(false);
                  setModelFilter("");
                }}
                onOpenChange={(isOpen) => {
                  setModelsOpen(isOpen);
                  if (!isOpen) setModelFilter("");
                }}
                toggle={(toggleRef: React.Ref<MenuToggleElement>) => (
                  <MenuToggle
                    ref={toggleRef}
                    onClick={() => setModelsOpen(!modelsOpen)}
                    isExpanded={modelsOpen}
                    style={{ width: "100%" }}
                  >
                    {modelId || "Choose a model"}
                  </MenuToggle>
                )}
              >
                <TextInputGroup>
                  <TextInputGroupMain
                    value={modelFilter}
                    onChange={(_event, value) => setModelFilter(value)}
                    placeholder="Filter models..."
                    autoFocus
                  />
                </TextInputGroup>
                <Divider />
                <SelectList>
                  {prettyModelOptions
                    .filter((m) => !modelFilter || m.id.toLowerCase().includes(modelFilter.toLowerCase()))
                    .map((m) => (
                      <SelectOption key={m.id} value={m.id} description={m.description}>
                        {m.label}
                      </SelectOption>
                    ))}
                </SelectList>
              </Select>
            </FormGroup>
          )}
          <FormGroup
            label="Model ID"
            fieldId="model-id"
            helperText="You can type any HF model id if it is not in the list."
            isRequired
          >
            <TextInput id="model-id" value={modelId} onChange={(_, value) => setModelId(value)} />
          </FormGroup>

          <Title headingLevel="h2" size="xl" style={{ marginTop: 16 }}>
            Deployment settings
          </Title>
          <FormGroup label="Inference Service name" fieldId="isvc-name" helperText="Defaults to model name">
            <TextInput id="isvc-name" value={inferenceName} onChange={(_, value) => setInferenceName(value)} />
          </FormGroup>
          <FormGroup label="PVC size" fieldId="pvc-size" helperText="Example: 80Gi">
            <TextInput id="pvc-size" value={pvcSize} onChange={(_, value) => setPvcSize(value)} />
          </FormGroup>
          <FormGroup label="StorageClass" fieldId="sc-name">
            <TextInput
              id="sc-name"
              value={storageClassName}
              onChange={(_, value) => setStorageClassName(value)}
            />
          </FormGroup>
          <FormGroup label="Tensor parallel size" fieldId="tensor-parallel">
            <TextInput
              id="tensor-parallel"
              type="number"
              value={tensorParallelSize}
              onChange={(_, value) => setTensorParallelSize(Number(value))}
            />
          </FormGroup>
          <FormGroup label="Pipeline parallel size" fieldId="pipeline-parallel">
            <TextInput
              id="pipeline-parallel"
              type="number"
              value={pipelineParallelSize}
              onChange={(_, value) => setPipelineParallelSize(Number(value))}
            />
          </FormGroup>
          <FormGroup label="Runtime name" fieldId="runtime-name">
            <TextInput
              id="runtime-name"
              value={runtimeName}
              onChange={(_, value) => setRuntimeName(value)}
            />
          </FormGroup>

          {submitMessage && (
            <Alert
              isInline
              variant={submitVariant}
              title={submitVariant === AlertVariant.success ? "Success" : "Something went wrong"}
            >
              {submitMessage}
            </Alert>
          )}

          <Button
            variant="primary"
            isDisabled={submitting || !modelId || !token}
            onClick={handleSubmit}
            isLoading={submitting}
          >
            Deploy model
          </Button>
        </Form>
      </PageSection>

      <Divider />

      <PageSection variant={PageSectionVariants.light}>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsCenter" }}>
          <FlexItem>
            <Title headingLevel="h2">
              Deployed Instances {namespace && `in ${namespace}`}
            </Title>
          </FlexItem>
          <FlexItem>
            {!hfInstancesLoaded && <Spinner size="md" />}
            {hfInstancesLoaded && (
              <Label color="blue" icon={<SyncIcon />}>
                Auto-refreshing
              </Label>
            )}
          </FlexItem>
        </Flex>
      </PageSection>

      <PageSection variant={PageSectionVariants.default}>
        {!hfInstancesLoaded ? (
          <Flex justifyContent={{ default: "justifyContentCenter" }}>
            <FlexItem>
              <Spinner size="lg" />
            </FlexItem>
            <FlexItem>Loading instances...</FlexItem>
          </Flex>
        ) : filteredInstances.length === 0 ? (
          <Alert variant={AlertVariant.default} isInline title="No deployments yet">
            {namespace
              ? `No HuggingFaceVLLMMultiNode deployments in "${namespace}" yet. Use the form above to deploy a model.`
              : "No HuggingFaceVLLMMultiNode deployments found. Use the form above to deploy a model."}
          </Alert>
        ) : (
          <Flex direction={{ default: "column" }} spaceItems={{ default: "spaceItemsMd" }}>
            {filteredInstances.map((instance) => {
              const name = instance.metadata?.name || "unknown";
              const ns = instance.metadata?.namespace || "unknown";
              const phase = instance.status?.phase || "Pending";
              const message = instance.status?.message;
              const endpoint = instance.status?.endpoint;
              const isvcReady = instance.status?.inferenceServiceReady;
              const modelId = instance.spec?.modelId;
              const isDeleting = deleting === name;

              return (
                <FlexItem key={`${ns}/${name}`} style={{ width: "100%" }}>
                  <Card>
                    <CardTitle>
                      <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsCenter" }}>
                        <FlexItem>
                          <strong>{name}</strong>
                          <Label color="grey" isCompact style={{ marginLeft: 8 }}>
                            {ns}
                          </Label>
                        </FlexItem>
                        <FlexItem>
                          <Flex spaceItems={{ default: "spaceItemsSm" }}>
                            <FlexItem>
                              <Label color={phaseColors[phase] || "grey"}>
                                {phase}
                              </Label>
                            </FlexItem>
                            {isvcReady !== undefined && (
                              <FlexItem>
                                <Label color={isvcReady ? "green" : "orange"}>
                                  InferenceService: {isvcReady ? "Ready" : "Not Ready"}
                                </Label>
                              </FlexItem>
                            )}
                          </Flex>
                        </FlexItem>
                      </Flex>
                    </CardTitle>
                    <CardBody>
                      <DescriptionList isHorizontal isCompact>
                        <DescriptionListGroup>
                          <DescriptionListTerm>Model</DescriptionListTerm>
                          <DescriptionListDescription>{modelId}</DescriptionListDescription>
                        </DescriptionListGroup>
                        {message && (
                          <DescriptionListGroup>
                            <DescriptionListTerm>Status Message</DescriptionListTerm>
                            <DescriptionListDescription>{message}</DescriptionListDescription>
                          </DescriptionListGroup>
                        )}
                        {endpoint && (
                          <DescriptionListGroup>
                            <DescriptionListTerm>Endpoint</DescriptionListTerm>
                            <DescriptionListDescription>
                              <a href={endpoint} target="_blank" rel="noopener noreferrer">
                                {endpoint}
                              </a>
                            </DescriptionListDescription>
                          </DescriptionListGroup>
                        )}
                        <DescriptionListGroup>
                          <DescriptionListTerm>Parallelism</DescriptionListTerm>
                          <DescriptionListDescription>
                            Tensor: {instance.spec?.tensorParallelSize || 1}, Pipeline: {instance.spec?.pipelineParallelSize || 2}
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                        <DescriptionListGroup>
                          <DescriptionListTerm>Storage</DescriptionListTerm>
                          <DescriptionListDescription>
                            {instance.spec?.pvcSize} ({instance.spec?.storageClassName})
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                      </DescriptionList>
                      <Divider style={{ margin: "16px 0" }} />
                      <Button
                        variant="danger"
                        icon={<TrashIcon />}
                        onClick={() => handleDelete(instance)}
                        isDisabled={isDeleting}
                        isLoading={isDeleting}
                      >
                        {isDeleting ? "Deleting..." : "Delete"}
                      </Button>
                    </CardBody>
                  </Card>
                </FlexItem>
              );
            })}
          </Flex>
        )}
      </PageSection>
    </Page>
  );
};

export default HfDeployPage;
