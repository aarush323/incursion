FROM node:22-bookworm-slim AS build
ENV NEXT_TELEMETRY_DISABLED=1 FIELD_API_ORIGIN=http://api:8047
WORKDIR /app
RUN npm install -g pnpm@12.28.0
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/web/tsconfig.json apps/web/next.config.mjs ./
COPY apps/web/app app
COPY apps/web/lib lib
COPY apps/web/components components
COPY apps/web/public public
RUN pnpm build

FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000 FIELD_API_ORIGIN=http://api:8047
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
CMD ["node","server.js"]
