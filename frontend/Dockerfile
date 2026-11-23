FROM node:22-alpine

WORKDIR /app

RUN corepack enable

COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend ./

ARG NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
ARG NEXT_SERVER_API_BASE_URL=http://backend:8000
ENV NEXT_PUBLIC_API_BASE_URL=${NEXT_PUBLIC_API_BASE_URL}
ENV NEXT_SERVER_API_BASE_URL=${NEXT_SERVER_API_BASE_URL}

RUN pnpm build

EXPOSE 3000

CMD ["pnpm", "start"]
