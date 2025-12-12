FROM registry.access.redhat.com/ubi9/nodejs-18:latest AS builder
WORKDIR /opt/app-root/src
# Copy only package.json to avoid permission on package-lock
COPY package.json ./
RUN npm install
# Copy the rest
COPY . .
RUN npm run build

FROM registry.access.redhat.com/ubi9/nodejs-18-minimal:latest
WORKDIR /opt/app-root/src
COPY --from=builder /opt/app-root/src/dist ./dist
RUN npm install -g http-server
EXPOSE 9001
CMD ["http-server", "dist", "-p", "9001", "-c-1"]
