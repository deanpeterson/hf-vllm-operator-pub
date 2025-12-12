FROM scratch

# Core bundle labels
LABEL operators.operatorframework.io.bundle.mediatype.v1=registry+v1
LABEL operators.operatorframework.io.bundle.manifests.v1=manifests/
LABEL operators.operatorframework.io.bundle.metadata.v1=metadata/
LABEL operators.operatorframework.io.bundle.package.v1=huggingface-vllm-multinode-operator
LABEL operators.operatorframework.io.bundle.channels.v1=alpha
LABEL operators.operatorframework.io.bundle.channel.default.v1=alpha

# OpenShift version compatibility
LABEL com.redhat.openshift.versions="v4.12-v4.21"

# Copy bundle files with proper permissions
COPY --chmod=644 manifests /manifests/
COPY --chmod=644 metadata /metadata/
