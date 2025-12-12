#!/bin/bash
set -e

# Configuration - Update these values for your environment
REGISTRY=${REGISTRY:-"quay.io/dpeterso"}
VERSION=${VERSION:-"0.1.0"}

OPERATOR_IMAGE="${REGISTRY}/hf-vllm-multinode-operator:v${VERSION}"
BUNDLE_IMAGE="${REGISTRY}/hf-vllm-multinode-bundle:v${VERSION}"
CATALOG_IMAGE="${REGISTRY}/hf-vllm-multinode-catalog:latest"

echo "=== Building OLM Bundle for OperatorHub ==="
echo "Operator Image: ${OPERATOR_IMAGE}"
echo "Bundle Image: ${BUNDLE_IMAGE}"
echo "Catalog Image: ${CATALOG_IMAGE}"
echo ""

# Step 1: Build and push the operator image
echo ">>> Step 1: Building operator image..."
podman build -t ${OPERATOR_IMAGE} -f Dockerfile .
podman push ${OPERATOR_IMAGE}

# Step 2: Update CSV with correct image reference
echo ">>> Step 2: Updating CSV with image reference..."
sed -i '' "s|quay.io/dpeterso/hf-vllm-multinode-operator:latest|${OPERATOR_IMAGE}|g" \
    bundle/manifests/huggingface-vllm-multinode-operator.clusterserviceversion.yaml

# Step 3: Build and push the bundle image
echo ">>> Step 3: Building bundle image..."
cd bundle
podman build -t ${BUNDLE_IMAGE} .
podman push ${BUNDLE_IMAGE}
cd ..

# Step 4: Update catalog with correct bundle image
echo ">>> Step 4: Updating catalog with bundle image..."
sed -i '' "s|quay.io/dpeterso/hf-vllm-multinode-bundle:v0.1.0|${BUNDLE_IMAGE}|g" \
    catalog/catalog.yaml

# Step 5: Build and push the catalog image
echo ">>> Step 5: Building catalog image..."
cd catalog
podman build -t ${CATALOG_IMAGE} .
podman push ${CATALOG_IMAGE}
cd ..

# Step 6: Update CatalogSource with correct image
echo ">>> Step 6: Updating CatalogSource..."
sed -i '' "s|quay.io/dpeterso/hf-vllm-multinode-catalog:latest|${CATALOG_IMAGE}|g" \
    catalog/catalog-source.yaml

echo ""
echo "=== Build Complete ==="
echo ""
echo "To deploy to OperatorHub, run:"
echo "  oc apply -f catalog/catalog-source.yaml"
echo ""
echo "Then go to the OpenShift Console:"
echo "  Operators -> OperatorHub -> Search for 'HuggingFace vLLM'"
echo ""
