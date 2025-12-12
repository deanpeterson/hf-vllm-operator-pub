FROM quay.io/operator-framework/opm:latest

# Copy the declarative config with correct permissions
COPY --chmod=644 catalog.yaml /configs/catalog.yaml

# Validate and serve
ENTRYPOINT ["opm", "serve", "/configs"]

# Expose grpc port
EXPOSE 50051

# Labels
LABEL operators.operatorframework.io.index.configs.v1=/configs
