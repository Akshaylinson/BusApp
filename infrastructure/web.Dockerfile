FROM node:22.22.0-alpine AS build
WORKDIR /srv
ENV NEXT_TELEMETRY_DISABLED=1
COPY package*.json ./
COPY apps/admin-web/package.json apps/admin-web/package.json
COPY apps/tracking-web/package.json apps/tracking-web/package.json
COPY packages/web-ui/package.json packages/web-ui/package.json
RUN npm ci --no-audit --no-fund
ARG APP
COPY packages/web-ui packages/web-ui
COPY apps/${APP} apps/${APP}
WORKDIR /srv/apps/${APP}
RUN npm run build

FROM node:22.22.0-alpine
ARG APP
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /srv
COPY --from=build /srv/apps/${APP}/.next/standalone ./
COPY --from=build /srv/apps/${APP}/.next/static ./apps/${APP}/.next/static
WORKDIR /srv/apps/${APP}
USER node
CMD ["node","server.js"]
