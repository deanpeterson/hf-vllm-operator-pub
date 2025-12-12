FROM quay.io/operator-framework/upstream-opm-builder AS builder

RUN opm index add \
    --bundles quay.io/dpeterso/hf-vllm-multinode-bundle:v0.1.0 \
    --tag quay.io/dpeterso/hf-vllm-multinode-index:latest \
    --mode semver

FROM quay.io/operator-framework/opm:latest

COPY --from=builder /database/index.db /database/index.db

ENTRYPOINT ["/bin/opm"]
CMD ["registry", "serve", "--database", "/database/index.db"]
