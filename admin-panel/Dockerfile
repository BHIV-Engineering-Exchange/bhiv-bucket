# Stage 1: Build the React (Vite) admin-panel application
FROM node:20-alpine AS build

WORKDIR /app

# Build-time API URL baked into the Vite bundle
ARG VITE_BUCKET_API_URL
ENV VITE_BUCKET_API_URL=$VITE_BUCKET_API_URL

COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# Stage 2: Serve the built static assets with Node serve
FROM node:20-alpine

WORKDIR /app

RUN npm install -g serve && \
    apk add --no-cache curl

COPY --from=build /app/dist /app/dist

RUN adduser --disabled-password --gecos "" frontend && \
    chown -R frontend:frontend /app

USER frontend

EXPOSE 3000

HEALTHCHECK --interval=15s --timeout=5s --retries=3 --start-period=10s \
    CMD curl -f http://localhost:3000/ || exit 1

CMD ["serve", "-s", "dist", "-l", "3000"]
