FROM node:22-alpine AS build
WORKDIR /src
COPY package*.json ./
RUN npm ci
COPY . .
# Same-origin API: nginx proxies /health, /markets/... etc. to the backend.
ENV VITE_API_BASE_URL=
RUN npm run build

FROM nginx:alpine
# openssl is used by the family password-gate entrypoint below.
RUN apk add --no-cache openssl
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint-auth.sh /docker-entrypoint.d/40-tembo-auth.sh
RUN chmod +x /docker-entrypoint.d/40-tembo-auth.sh
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 80
