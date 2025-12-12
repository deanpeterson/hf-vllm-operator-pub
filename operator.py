import logging
import os
import time

import kopf
from kubernetes import client, config
from kubernetes.client.rest import ApiException

# For in-cluster execution, Kopf sets this up, but this doesn't hurt.
config.load_incluster_config()

LOG = logging.getLogger(__name__)


@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    # Make Kopf a bit less chatty if you want
    settings.posting.level = logging.INFO


@kopf.on.startup()
def ensure_plugin_on_startup(logger, **_):
    """
    Deploy the console plugin once the operator starts so users see it without
    needing to create a CR first.
    """
    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    route_api = client.CustomObjectsApi()
    _ensure_console_plugin(logger, core, apps, route_api)


@kopf.on.cleanup()
def cleanup_plugin_on_shutdown(logger, **_):
    """
    Cleanup handler when the operator is shutting down.
    Note: Plugin cleanup is handled automatically via ownerReferences:
    - Namespace-scoped resources (Deployment, Service, Route) are owned by operator Deployment
    - ConsolePlugin CR is owned by the operator's ClusterRole
    When OLM deletes these owners, K8s garbage collection cleans up the plugin resources.
    """
    logger.info("Operator shutting down. Plugin resources will be cleaned up by K8s GC.")




@kopf.on.create("ai.dean.dev", "v1alpha1", "huggingfacevllmmultinodes")
@kopf.on.resume("ai.dean.dev", "v1alpha1", "huggingfacevllmmultinodes")
@kopf.on.timer("ai.dean.dev", "v1alpha1", "huggingfacevllmmultinodes", interval=30.0)
def create_hf_vllm(spec, name, namespace, uid, logger, **kwargs):
    """
    Handle creation of HuggingFaceVLLMMultiNode:
    1. Ensure PVC
    2. Create & wait for download Job
    3. Create / patch InferenceService
    4. Create / patch external Service
    5. Create / patch OpenShift Route for external access

    NOTE: We assume the ServingRuntime (e.g. vllm-multinode-runtime)
    has already been created in this namespace via:

      oc process vllm-multinode-runtime-template -n redhat-ods-applications \\
        | oc apply -n <namespace> -f -
    """

    core = client.CoreV1Api()
    batch = client.BatchV1Api()
    crd_api = client.CustomObjectsApi()
    kserve_api = client.CustomObjectsApi()
    route_api = client.CustomObjectsApi()
    apps = client.AppsV1Api()

    model_id = spec["modelId"]
    hf_secret_name = spec["hfSecretRef"]
    pvc_size = spec["pvcSize"]
    storage_class = spec["storageClassName"]
    isvc_name = spec.get("inferenceServiceName", name)
    tensor_parallel = int(spec.get("tensorParallelSize", 1))
    pipeline_parallel = int(spec.get("pipelineParallelSize", 2))
    runtime_name = spec.get("runtimeName", "vllm-multinode-runtime")

    pvc_name = f"hf-{isvc_name}-pvc"
    job_name = f"download-{isvc_name}"
    route_name = f"{isvc_name}-external-route"

    # KServe's predictor service (headless): <name>-predictor
    predictor_svc_name = f"{isvc_name}-predictor"
    # Our external ClusterIP service that fronts the predictor:
    external_svc_name = f"{isvc_name}-external"

    logger.info(f"Starting reconcile for {name} in {namespace}")
    _update_status(
        crd_api,
        name,
        namespace,
        phase="Pending",
        message="Starting reconciliation",
    )

    # Ensure the console plugin is installed/updated once per reconcile.
    _ensure_console_plugin(logger, core, apps, route_api)

    # 1. Ensure PVC
    logger.info(f"Ensuring PVC {pvc_name}")
    try:
        core.read_namespaced_persistent_volume_claim(pvc_name, namespace)
        logger.info("PVC already exists")
    except ApiException as e:
        if e.status == 404:
            pvc_body = client.V1PersistentVolumeClaim(
                api_version="v1",
                kind="PersistentVolumeClaim",
                metadata=client.V1ObjectMeta(name=pvc_name, namespace=namespace),
                spec=client.V1PersistentVolumeClaimSpec(
                    access_modes=["ReadWriteMany"],
                    volume_mode="Filesystem",
                    storage_class_name=storage_class,
                    resources=client.V1ResourceRequirements(
                        requests={"storage": pvc_size}
                    ),
                ),
            )
            core.create_namespaced_persistent_volume_claim(namespace, pvc_body)
            logger.info("PVC created")
        else:
            raise

    # 2. Create model download Job if not exists
    logger.info(f"Ensuring download Job {job_name}")
    try:
        batch.read_namespaced_job(job_name, namespace)
        logger.info("Download Job already exists")
    except ApiException as e:
        if e.status == 404:
            _update_status(
                crd_api,
                name,
                namespace,
                phase="DownloadingModel",
                message="Creating download Job",
            )
            job_body = _build_download_job(
                job_name=job_name,
                namespace=namespace,
                pvc_name=pvc_name,
                hf_secret_name=hf_secret_name,
                model_id=model_id,
            )
            batch.create_namespaced_job(namespace, job_body)
            logger.info("Download Job created")
        else:
            raise

    # Wait for Job to succeed
    logger.info("Waiting for model download Job to succeed...")
    _wait_for_job_success(batch, job_name, namespace, logger)

    # 3. Create / patch InferenceService
    logger.info(f"Ensuring InferenceService {isvc_name}")
    _update_status(
        crd_api,
        name,
        namespace,
        phase="DeployingInferenceService",
        message=f"Creating or patching InferenceService {isvc_name}",
    )

    storage_uri = f"pvc://{pvc_name}/{model_id}"
    isvc_body = {
        "apiVersion": "serving.kserve.io/v1beta1",
        "kind": "InferenceService",
        "metadata": {
            "name": isvc_name,
            "namespace": namespace,
            "annotations": {
                "serving.kserve.io/deploymentMode": "RawDeployment",
                "serving.kserve.io/autoscalerClass": "none",
                # This currently doesn't do anything for RawDeployment tech preview,
                # but we leave it in case future ODH starts honoring it.
                "serving.kserve.io/enable-route": "true",
            },
        },
        "spec": {
            "predictor": {
                "model": {
                    "modelFormat": {"name": "vLLM"},
                    "runtime": runtime_name,
                    "storageUri": storage_uri,
                },
                "workerSpec": {
                    "tensorParallelSize": tensor_parallel,
                    "pipelineParallelSize": pipeline_parallel,
                },
            }
        },
    }

    try:
        kserve_api.get_namespaced_custom_object(
            group="serving.kserve.io",
            version="v1beta1",
            namespace=namespace,
            plural="inferenceservices",
            name=isvc_name,
        )
        logger.info("InferenceService already exists, patching with new spec")

        patch_body = {
            "metadata": {
                "annotations": isvc_body["metadata"]["annotations"],
            },
            "spec": isvc_body["spec"],
        }

        kserve_api.patch_namespaced_custom_object(
            group="serving.kserve.io",
            version="v1beta1",
            namespace=namespace,
            plural="inferenceservices",
            name=isvc_name,
            body=patch_body,
        )
        logger.info("InferenceService patched")
    except ApiException as e:
        if e.status == 404:
            kserve_api.create_namespaced_custom_object(
                group="serving.kserve.io",
                version="v1beta1",
                namespace=namespace,
                plural="inferenceservices",
                body=isvc_body,
            )
            logger.info("InferenceService created")
        else:
            raise

    # 4. Create / patch external ClusterIP Service that fronts the predictor
    #    selector: app=isvc.<name>-predictor
    #    port 80 -> targetPort 8080 (pod port)
    logger.info(f"Ensuring external Service {external_svc_name}")
    external_svc_body = client.V1Service(
        api_version="v1",
        kind="Service",
        metadata=client.V1ObjectMeta(
            name=external_svc_name,
            namespace=namespace,
            labels={
                "app.kubernetes.io/managed-by": "hf-vllm-operator",
            },
            owner_references=[
                client.V1OwnerReference(
                    api_version="ai.dean.dev/v1alpha1",
                    kind="HuggingFaceVLLMMultiNode",
                    name=name,
                    uid=uid,
                    controller=True,
                )
            ],
        ),
        spec=client.V1ServiceSpec(
            selector={
                "app": f"isvc.{isvc_name}-predictor",
            },
            ports=[
                client.V1ServicePort(
                    name="http",
                    port=80,
                    target_port=8080,
                    protocol="TCP",
                )
            ],
            type="ClusterIP",
        ),
    )

    try:
        core.read_namespaced_service(external_svc_name, namespace)
        # Optional: patch in case selector/ports change
        core.patch_namespaced_service(external_svc_name, namespace, external_svc_body)
        logger.info("External Service patched")
    except ApiException as e:
        if e.status == 404:
            core.create_namespaced_service(namespace, external_svc_body)
            logger.info("External Service created")
        else:
            raise

    # 5. Create / patch OpenShift Route for external access (points at external svc)
    logger.info(f"Ensuring Route {route_name} for service {external_svc_name}")
    route_body = {
        "apiVersion": "route.openshift.io/v1",
        "kind": "Route",
        "metadata": {
            "name": route_name,
            "namespace": namespace,
            "labels": {
                "app.kubernetes.io/managed-by": "hf-vllm-operator",
            },
            "ownerReferences": [
                {
                    "apiVersion": "ai.dean.dev/v1alpha1",
                    "kind": "HuggingFaceVLLMMultiNode",
                    "name": name,
                    "uid": uid,
                    "controller": True,
                }
            ],
        },
        "spec": {
            "to": {
                "kind": "Service",
                "name": external_svc_name,
                "weight": 100,
            },
            "port": {
                "targetPort": "http",
            },
            "tls": {
                "termination": "edge",
            },
        },
    }

    _ensure_route(route_api, route_body, namespace, route_name, logger)

    _update_status(
        crd_api,
        name,
        namespace,
        phase="DeployingInferenceService",
        message="InferenceService, external Service and Route created; waiting for readiness",
    )


def _ensure_route(route_api, route_body, namespace, route_name, logger, retry_interval=5):
    """
    Keep trying to create or patch the Route until it is confirmed to exist.
    """
    while True:
        try:
            route_api.get_namespaced_custom_object(
                group="route.openshift.io",
                version="v1",
                namespace=namespace,
                plural="routes",
                name=route_name,
            )
            try:
                route_api.patch_namespaced_custom_object(
                    group="route.openshift.io",
                    version="v1",
                    namespace=namespace,
                    plural="routes",
                    name=route_name,
                    body=route_body,
                )
                logger.info("Route exists and patched")
            except ApiException as patch_err:
                logger.warning(f"Failed to patch Route {route_name}: {patch_err}")
            return
        except ApiException as e:
            if e.status == 404:
                try:
                    route_api.create_namespaced_custom_object(
                        group="route.openshift.io",
                        version="v1",
                        namespace=namespace,
                        plural="routes",
                        body=route_body,
                    )
                    logger.info("Route created, verifying existence...")
                except ApiException as create_err:
                    if create_err.status == 409:
                        logger.info("Route already exists after create attempt; retrying check")
                    else:
                        logger.warning(f"Failed to create Route {route_name}: {create_err}")
            else:
                logger.warning(f"Failed to get Route {route_name}: {e}")
        time.sleep(retry_interval)


def _get_operator_namespace():
    """Get the namespace where the operator is running."""
    try:
        with open("/var/run/secrets/kubernetes.io/serviceaccount/namespace", "r") as f:
            return f.read().strip()
    except Exception:
        return os.environ.get("WATCH_NAMESPACE", "default")


def _get_operator_deployment_owner_ref(apps_api, namespace, logger):
    """Get the operator deployment to use as owner reference for plugin resources."""
    try:
        dep = apps_api.read_namespaced_deployment("hf-vllm-operator", namespace)
        return client.V1OwnerReference(
            api_version="apps/v1",
            kind="Deployment",
            name=dep.metadata.name,
            uid=dep.metadata.uid,
            controller=True,
        )
    except ApiException as e:
        logger.warning(f"Could not get operator deployment for owner reference: {e}")
        return None


def _ensure_console_plugin(logger, core_api, apps_api, route_api):
    """
    Deploy the console plugin (Deployment/Service/Route) and register the ConsolePlugin CR.

    Plugin namespace-scoped resources are deployed in the OPERATOR's namespace with
    ownerReferences to the operator Deployment. When OLM deletes the operator Deployment,
    K8s garbage collection will automatically delete these resources.

    The cluster-scoped ConsolePlugin CR is owned by the operator's ClusterRole,
    which OLM also deletes on uninstall, triggering GC of the ConsolePlugin.
    """
    plugin_image = os.environ.get(
        "HF_VLLM_PLUGIN_IMAGE", "quay.io/dpeterso/hf-vllm-console-plugin:latest"
    )
    plugin_pull_secret = os.environ.get("HF_VLLM_PLUGIN_PULL_SECRET")
    deploy_name = "hf-vllm-console-plugin"
    svc_name = "hf-vllm-console-plugin"
    route_name = "hf-vllm-console-plugin"
    plugin_cr_name = "hf-vllm-console-plugin"
    serving_cert_secret = f"{svc_name}-tls"

    # Deploy plugin resources in the operator's namespace for automatic cleanup
    plugin_namespace = _get_operator_namespace()
    logger.info(f"Deploying console plugin in operator namespace: {plugin_namespace}")

    # Get operator Deployment to use as owner for namespace-scoped resources
    operator_owner_ref = _get_operator_deployment_owner_ref(apps_api, plugin_namespace, logger)
    owner_refs = [operator_owner_ref] if operator_owner_ref else None

    svc_body = client.V1Service(
        api_version="v1",
        kind="Service",
        metadata=client.V1ObjectMeta(
            name=svc_name,
            namespace=plugin_namespace,
            labels={"app": deploy_name},
            annotations={
                # Inject a serving cert Secret for TLS so the console can proxy to the Service.
                "service.alpha.openshift.io/serving-cert-secret-name": serving_cert_secret
            },
            owner_references=owner_refs,
        ),
        spec=client.V1ServiceSpec(
            selector={"app": deploy_name},
            ports=[
                client.V1ServicePort(
                    name="http",
                    port=9001,
                    target_port=9001,
                )
            ],
            type="ClusterIP",
        ),
    )

    try:
        core_api.read_namespaced_service(svc_name, plugin_namespace)
        core_api.patch_namespaced_service(svc_name, plugin_namespace, svc_body)
        logger.info("Console plugin Service patched")
    except ApiException as e:
        if e.status == 404:
            core_api.create_namespaced_service(plugin_namespace, svc_body)
            logger.info("Console plugin Service created")
        else:
            logger.warning(f"Failed to ensure console plugin Service: {e}")
            return

    dep_body = client.V1Deployment(
        api_version="apps/v1",
        kind="Deployment",
        metadata=client.V1ObjectMeta(
            name=deploy_name,
            namespace=plugin_namespace,
            labels={"app": deploy_name},
            owner_references=owner_refs,
        ),
        spec=client.V1DeploymentSpec(
            replicas=1,
            selector=client.V1LabelSelector(match_labels={"app": deploy_name}),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(labels={"app": deploy_name}),
                spec=client.V1PodSpec(
                    image_pull_secrets=(
                        [client.V1LocalObjectReference(name=plugin_pull_secret)]
                        if plugin_pull_secret
                        else None
                    ),
                    volumes=[
                        client.V1Volume(
                            name="tls",
                            secret=client.V1SecretVolumeSource(
                                secret_name=serving_cert_secret, optional=True
                            ),
                        )
                    ],
                    containers=[
                        client.V1Container(
                            name="plugin-server",
                            image=plugin_image,
                            image_pull_policy="Always",
                            command=["/bin/sh", "-c"],
                            args=[
                                "while [ ! -f /etc/tls/tls.crt ] || [ ! -f /etc/tls/tls.key ]; do "
                                "echo 'Waiting for TLS cert...'; sleep 2; "
                                "done; "
                                "http-server dist -p 9001 -S -C /etc/tls/tls.crt -K /etc/tls/tls.key -c-1"
                            ],
                            ports=[client.V1ContainerPort(container_port=9001)],
                            volume_mounts=[
                                client.V1VolumeMount(
                                    name="tls", mount_path="/etc/tls", read_only=True
                                )
                            ],
                        )
                    ],
                ),
            ),
        ),
    )

    try:
        apps_api.read_namespaced_deployment(deploy_name, plugin_namespace)
        apps_api.patch_namespaced_deployment(deploy_name, plugin_namespace, dep_body)
        logger.info("Console plugin Deployment patched")
    except ApiException as e:
        if e.status == 404:
            apps_api.create_namespaced_deployment(plugin_namespace, dep_body)
            logger.info("Console plugin Deployment created")
        else:
            logger.warning(f"Failed to ensure console plugin Deployment: {e}")
            return

    route_metadata = {
        "name": route_name,
        "namespace": plugin_namespace,
        "labels": {"app": deploy_name},
    }
    if operator_owner_ref:
        route_metadata["ownerReferences"] = [{
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "name": operator_owner_ref.name,
            "uid": operator_owner_ref.uid,
            "controller": True,
        }]
    route_body = {
        "apiVersion": "route.openshift.io/v1",
        "kind": "Route",
        "metadata": route_metadata,
        "spec": {
            "to": {"kind": "Service", "name": svc_name, "weight": 100},
            "port": {"targetPort": 9001},
            "tls": {"termination": "edge"},
        },
    }
    _ensure_route(route_api, route_body, plugin_namespace, route_name, logger)

    console_api = client.CustomObjectsApi()
    rbac_api = client.RbacAuthorizationV1Api()

    # Find the operator's ClusterRole to use as owner for the ConsolePlugin.
    # OLM creates a ClusterRole from the CSV's clusterPermissions, and deletes it on uninstall.
    # By setting the ConsolePlugin's ownerReference to this ClusterRole, Kubernetes
    # garbage collection will automatically delete the ConsolePlugin when the operator is uninstalled.
    clusterrole_owner_ref = None
    try:
        # OLM names the ClusterRole based on the CSV name
        clusterroles = rbac_api.list_cluster_role(
            label_selector="olm.owner=huggingface-vllm-multinode-operator.v0.1.0"
        )
        if clusterroles.items:
            cr = clusterroles.items[0]
            clusterrole_owner_ref = {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "ClusterRole",
                "name": cr.metadata.name,
                "uid": cr.metadata.uid,
            }
            logger.info(f"Found ClusterRole {cr.metadata.name} for ConsolePlugin owner reference")
        else:
            # Try finding by name pattern if label doesn't exist
            clusterroles = rbac_api.list_cluster_role()
            for cr in clusterroles.items:
                if cr.metadata.name and "hf-vllm" in cr.metadata.name.lower():
                    clusterrole_owner_ref = {
                        "apiVersion": "rbac.authorization.k8s.io/v1",
                        "kind": "ClusterRole",
                        "name": cr.metadata.name,
                        "uid": cr.metadata.uid,
                    }
                    logger.info(f"Found ClusterRole {cr.metadata.name} for ConsolePlugin owner reference")
                    break
    except ApiException as e:
        logger.warning(f"Failed to find ClusterRole for owner reference: {e}")

    # Build metadata for ConsolePlugin with ownerReference to ClusterRole
    console_plugin_metadata = {
        "name": plugin_cr_name,
        "labels": {
            "app.kubernetes.io/managed-by": "hf-vllm-multinode-operator",
        },
    }
    if clusterrole_owner_ref:
        console_plugin_metadata["ownerReferences"] = [clusterrole_owner_ref]

    console_plugin_body = {
        "apiVersion": "console.openshift.io/v1",
        "kind": "ConsolePlugin",
        "metadata": console_plugin_metadata,
        "spec": {
            "displayName": "HF vLLM Multi-Node",
            "backend": {
                "type": "Service",
                "service": {
                    "name": svc_name,
                    "namespace": plugin_namespace,
                    "port": 9001,
                },
            },
        },
    }
    try:
        existing = console_api.get_cluster_custom_object(
            group="console.openshift.io",
            version="v1",
            plural="consoleplugins",
            name=plugin_cr_name,
        )
        # Update ownerReferences if we found a ClusterRole and it's not already set
        if clusterrole_owner_ref:
            existing_owners = existing.get("metadata", {}).get("ownerReferences", [])
            owner_uid = clusterrole_owner_ref.get("uid")
            if not any(o.get("uid") == owner_uid for o in existing_owners):
                console_plugin_body["metadata"]["ownerReferences"] = [clusterrole_owner_ref]

        console_api.patch_cluster_custom_object(
            group="console.openshift.io",
            version="v1",
            plural="consoleplugins",
            name=plugin_cr_name,
            body=console_plugin_body,
        )
        logger.info("ConsolePlugin resource patched")
    except ApiException as e:
        if e.status == 404:
            console_api.create_cluster_custom_object(
                group="console.openshift.io",
                version="v1",
                plural="consoleplugins",
                body=console_plugin_body,
            )
            logger.info("ConsolePlugin resource created")
        else:
            logger.warning(f"Failed to ensure ConsolePlugin resource: {e}")


@kopf.on.delete("ai.dean.dev", "v1alpha1", "huggingfacevllmmultinodes")
def delete_hf_vllm(spec, name, namespace, logger, **kwargs):
    """
    When the HF CR is deleted, clean up:
      - The download Job
      - The InferenceService
      - The external Service
      - The Route
    PVC is kept for reuse.
    """
    batch = client.BatchV1Api()
    kserve_api = client.CustomObjectsApi()
    core = client.CoreV1Api()
    route_api = client.CustomObjectsApi()

    isvc_name = spec.get("inferenceServiceName", name)
    job_name = f"download-{isvc_name}"
    route_name = f"{isvc_name}-external-route"
    external_svc_name = f"{isvc_name}-external"

    # Job
    try:
        batch.delete_namespaced_job(
            name=job_name,
            namespace=namespace,
            body=client.V1DeleteOptions(
                propagation_policy="Background",
            ),
        )
        logger.info(f"Deleted Job {job_name}")
    except ApiException as e:
        if e.status != 404:
            logger.warning(f"Failed to delete Job {job_name}: {e}")

    # InferenceService
    try:
        kserve_api.delete_namespaced_custom_object(
            group="serving.kserve.io",
            version="v1beta1",
            namespace=namespace,
            plural="inferenceservices",
            name=isvc_name,
            body=client.V1DeleteOptions(
                propagation_policy="Background",
            ),
        )
        logger.info(f"Deleted InferenceService {isvc_name}")
    except ApiException as e:
        if e.status != 404:
            logger.warning(f"Failed to delete InferenceService {isvc_name}: {e}")

    # External Service
    try:
        core.delete_namespaced_service(
            name=external_svc_name,
            namespace=namespace,
        )
        logger.info(f"Deleted external Service {external_svc_name}")
    except ApiException as e:
        if e.status != 404:
            logger.warning(f"Failed to delete external Service {external_svc_name}: {e}")

    # Route
    try:
        route_api.delete_namespaced_custom_object(
            group="route.openshift.io",
            version="v1",
            namespace=namespace,
            plural="routes",
            name=route_name,
            body=client.V1DeleteOptions(
                propagation_policy="Background",
            ),
        )
        logger.info(f"Deleted Route {route_name}")
    except ApiException as e:
        if e.status != 404:
            logger.warning(f"Failed to delete Route {route_name}: {e}")


def _build_download_job(
    job_name: str,
    namespace: str,
    pvc_name: str,
    hf_secret_name: str,
    model_id: str,
):
    """
    Job that uses huggingface_hub.snapshot_download to pull the model
    from Hugging Face onto the PVC.
    """
    return client.V1Job(
        api_version="batch/v1",
        kind="Job",
        metadata=client.V1ObjectMeta(name=job_name, namespace=namespace),
        spec=client.V1JobSpec(
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(labels={"app": job_name}),
                spec=client.V1PodSpec(
                    restart_policy="Never",
                    volumes=[
                        client.V1Volume(
                            name="model-volume",
                            persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(
                                claim_name=pvc_name
                            ),
                        )
                    ],
                    init_containers=[
                        client.V1Container(
                            name="fix-volume-permissions",
                            image="quay.io/quay/busybox:latest",
                            command=["sh", "-c"],
                            args=[
                                "mkdir -p /mnt/models || true"
                            ],
                            volume_mounts=[
                                client.V1VolumeMount(
                                    name="model-volume",
                                    mount_path="/mnt/models",
                                )
                            ],
                        )
                    ],
                    containers=[
                        client.V1Container(
                            name="download-model",
                            image="registry.access.redhat.com/ubi9/python-39",
                            image_pull_policy="IfNotPresent",
                            env=[
                                client.V1EnvVar(
                                    name="HF_TOKEN",
                                    value_from=client.V1EnvVarSource(
                                        secret_key_ref=client.V1SecretKeySelector(
                                            name=hf_secret_name, key="token"
                                        )
                                    ),
                                ),
                                client.V1EnvVar(
                                    name="MODEL_ID",
                                    value=model_id,
                                ),
                            ],
                            command=["bash", "-c"],
                            args=[
                                "pip install --no-cache-dir 'huggingface_hub>=0.25.0' && "
                                "python -c \"import os; "
                                "from huggingface_hub import snapshot_download; "
                                "model_id=os.environ['MODEL_ID']; "
                                "token=os.environ.get('HF_TOKEN'); "
                                "target=f'/mnt/models/{model_id}'; "
                                "snapshot_download(repo_id=model_id, local_dir=target, token=token, local_dir_use_symlinks=False)\""
                            ],
                            volume_mounts=[
                                client.V1VolumeMount(
                                    name="model-volume",
                                    mount_path="/mnt/models",
                                )
                            ],
                            resources=client.V1ResourceRequirements(
                                requests={"memory": "40Gi"}
                            ),
                        )
                    ],
                ),
            )
        ),
    )


def _wait_for_job_success(batch_api, job_name, namespace, logger, timeout=3600):
    start = time.time()
    while True:
        job = batch_api.read_namespaced_job(job_name, namespace)
        status = job.status
        if status.succeeded and status.succeeded >= 1:
            logger.info("Download Job succeeded")
            return
        if status.failed and status.failed >= 1:
            raise RuntimeError(f"Download Job {job_name} failed")
        if time.time() - start > timeout:
            raise TimeoutError(f"Download Job {job_name} did not complete in time")
        time.sleep(10)


def _update_status(api, name, namespace, **fields):
    body = {"status": fields}
    try:
        api.patch_namespaced_custom_object_status(
            group="ai.dean.dev",
            version="v1alpha1",
            namespace=namespace,
            plural="huggingfacevllmmultinodes",
            name=name,
            body=body,
        )
    except ApiException as e:
        # Don't kill reconcile on status failures
        LOG.warning(f"Failed to update status for {name}: {e}")
