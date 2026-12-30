package ma.uca.code212.buildresult;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

final class BuildResultProviderServer implements AutoCloseable {
    private final HttpServer server;
    private final boolean omitCommit;

    BuildResultProviderServer(boolean omitCommit) throws IOException {
        this.omitCommit = omitCommit;
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/build-result", this::handle);
    }

    void start() {
        server.start();
    }

    int port() {
        return server.getAddress().getPort();
    }

    @Override
    public void close() {
        server.stop(0);
    }

    private void handle(HttpExchange exchange) throws IOException {
        try (exchange) {
            if (!"GET".equals(exchange.getRequestMethod())) {
                respond(exchange, 405, "{\"error\":\"method not allowed\"}");
                return;
            }
            if (!"/build-result".equals(exchange.getRequestURI().getPath())) {
                respond(exchange, 404, "{\"error\":\"not found\"}");
                return;
            }

            Map<String, String> query = parseQuery(exchange.getRequestURI().getRawQuery());
            String commit = query.get("commit");
            String buildNumber = query.get("buildNumber");
            if (commit == null || buildNumber == null) {
                respond(exchange, 400, "{\"error\":\"commit and buildNumber are required\"}");
                return;
            }

            int number;
            try {
                number = Integer.parseInt(buildNumber);
            } catch (NumberFormatException exception) {
                respond(exchange, 400, "{\"error\":\"invalid buildNumber\"}");
                return;
            }

            String body = omitCommit
                ? "{\"buildNumber\":" + number + ",\"passed\":true}"
                : "{\"commit\":\"" + commit + "\",\"buildNumber\":" + number
                    + ",\"passed\":true}";
            respond(exchange, 200, body);
        }
    }

    private Map<String, String> parseQuery(String rawQuery) {
        Map<String, String> values = new HashMap<>();
        if (rawQuery == null || rawQuery.isBlank()) {
            return values;
        }
        for (String part : rawQuery.split("&")) {
            int separator = part.indexOf('=');
            if (separator > 0) {
                String key = URLDecoder.decode(part.substring(0, separator), StandardCharsets.UTF_8);
                String value = URLDecoder.decode(part.substring(separator + 1), StandardCharsets.UTF_8);
                values.put(key, value);
            }
        }
        return values;
    }

    private void respond(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
    }
}