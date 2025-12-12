# HF vLLM Console Plugin

OpenShift Console dynamic plugin that lets you:

- Enter a Hugging Face token and store it as a Secret in your namespace.
- List models from your Hugging Face account (using the token) and select one to deploy.
- Create the `HuggingFaceVLLMMultiNode` custom resource that drives the multinode vLLM operator.

## Build locally

```bash
cd console-plugin
npm install
npm run build
```

The bundle is written to `dist/` as `plugin.js` plus `plugin-manifest.json`.

## Dev mode

```bash
npm run start
```

The dev server runs on port 9001. Add it in the OpenShift Console by going to **Cluster Settings → Console → Command Line Interface → Add** and pointing at `http://localhost:9001/` (or expose via `oc port-forward` from your workstation).

## Deploy as an image (example)

```bash
podman build -t quay.io/<user>/hf-vllm-console-plugin:latest .
podman push quay.io/<user>/hf-vllm-console-plugin:latest
```

Then create a `ConsolePlugin` resource that references the image. You can model it after:

```yaml
apiVersion: console.openshift.io/v1
kind: ConsolePlugin
metadata:
  name: hf-vllm-console-plugin
spec:
  displayName: HF vLLM Multi-Node
  backend:
    type: Deployment
    image: quay.io/<user>/hf-vllm-console-plugin:latest
  proxy:
    services: []
```

Enable the plugin in **Cluster Settings → Console → Plugins**.

## Notes

- The form writes the token to a Secret using `stringData.token`. It updates the Secret on conflict.
- The model list uses the Hugging Face `/api/whoami-v2` and `/api/models` endpoints with the provided token. If you do not want to call HF directly from the browser, swap the fetch calls for your own proxy endpoint.
- The custom resource name defaults to the model name suffix; adjust the `Inference Service name` field to override. The Secret name must match the operator expectation (`hfSecretRef` field). Update defaults in `src/components/HfDeployPage.tsx` as needed.
