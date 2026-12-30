package ma.uca.code212.canary;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.DoubleAdder;
import java.util.concurrent.atomic.LongAdder;
import java.util.stream.Collectors;
import ma.uca.code212.Reservation;
import ma.uca.code212.ServiceReservations;

/**
 * Thin instrumented HTTP entrypoint for Chantier 05 progressive delivery.
 * Reuses ma.uca.code212.ServiceReservations and Reservation from reservations-1.0.0.jar
 * without modifying Chantiers 01, 02, or 03.
 */
public final class ProgressiveDeliveryApplication {
    private static final double[] DURATION_BUCKETS_SECONDS = {
        0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 1.5, 2.0, 5.0
    };
    private static final Set<String> SLOW_ELIGIBLE_ROUTES = Set.of(
        "/materiels",
        "/reservations",
        "/demo-latency"
    );

    private static final ConcurrentHashMap<RequestKey, LongAdder> REQUEST_COUNTS =
        new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<DurationKey, DurationHistogram> DURATION_HISTOGRAMS =
        new ConcurrentHashMap<>();

    private ProgressiveDeliveryApplication() {}

    public static void main(String[] args) throws IOException {
        int port = args.length == 0
            ? Integer.parseInt(envOrDefault("SERVER_PORT", "8080"))
            : Integer.parseInt(args[0]);
        String bindAddress = envOrDefault("SERVER_ADDRESS", "0.0.0.0");
        String appVersion = envOrDefault("APP_VERSION", "v2");
        String appVariant = envOrDefault("APP_VARIANT", "healthy");
        long artificialLatencyMs = parseLongOrDefault(envOrDefault("ARTIFICIAL_LATENCY_MS", "0"), 0L);

        var service = new ServiceReservations();
        var debut = LocalDateTime.of(2026, 12, 15, 9, 0);
        service.reserver("CAM-01", "Equipe demo", debut, debut.plusHours(1));

        var server = HttpServer.create(new InetSocketAddress(bindAddress, port), 0);
        // Use a small thread pool so concurrent 1.5s degraded requests don't serialize /health or /metrics.
        server.setExecutor(Executors.newFixedThreadPool(16));

        server.createContext("/health", exchange ->
            handle(exchange, "/health", appVersion, appVariant, 0L, () -> "ok\n", "text/plain; charset=UTF-8")
        );

        server.createContext("/version", exchange ->
            handle(
                exchange,
                "/version",
                appVersion,
                appVariant,
                0L,
                () -> String.format(
                    "{\"service\":\"reservations\",\"version\":\"%s\",\"variant\":\"%s\",\"artificialLatencyMs\":%d}%n",
                    escapeJson(appVersion),
                    escapeJson(appVariant),
                    artificialLatencyMs
                ),
                "application/json; charset=UTF-8"
            )
        );

        server.createContext("/materiels", exchange ->
            handle(
                exchange,
                "/materiels",
                appVersion,
                appVariant,
                artificialLatencyMs,
                () -> service.catalogue().entrySet().stream()
                    .sorted(Map.Entry.comparingByKey())
                    .map(entry -> entry.getKey() + " " + entry.getValue())
                    .collect(Collectors.joining("\n", "", "\n")),
                "text/plain; charset=UTF-8"
            )
        );

        server.createContext("/reservations", exchange ->
            handle(
                exchange,
                "/reservations",
                appVersion,
                appVariant,
                artificialLatencyMs,
                () -> service.lister().stream()
                    .map(Reservation::toString)
                    .collect(Collectors.joining("\n", "", "\n")),
                "text/plain; charset=UTF-8"
            )
        );

        server.createContext("/demo-latency", exchange ->
            handle(
                exchange,
                "/demo-latency",
                appVersion,
                appVariant,
                artificialLatencyMs,
                () -> String.format(
                    "{\"route\":\"/demo-latency\",\"version\":\"%s\",\"variant\":\"%s\",\"artificialLatencyMs\":%d}%n",
                    escapeJson(appVersion),
                    escapeJson(appVariant),
                    artificialLatencyMs
                ),
                "application/json; charset=UTF-8"
            )
        );

        server.createContext("/metrics", exchange ->
            serveMetrics(exchange, appVersion, appVariant)
        );

        server.start();
        System.out.printf(
            "Code 212 Chantier 05 listening on http://%s:%d (version=%s, variant=%s, artificialLatencyMs=%d)%n",
            bindAddress,
            server.getAddress().getPort(),
            appVersion,
            appVariant,
            artificialLatencyMs
        );
    }

    @FunctionalInterface
    private interface BodySupplier {
        String get();
    }

    private static void handle(
        HttpExchange exchange,
        String expectedRoute,
        String appVersion,
        String appVariant,
        long artificialLatencyMs,
        BodySupplier bodySupplier,
        String contentType
    ) throws IOException {
        long startNanos = System.nanoTime();
        int status = 200;
        String method = exchange.getRequestMethod();
        String path = exchange.getRequestURI().getPath();
        String body;
        boolean recorded = false;

        try (exchange) {
            if (!expectedRoute.equals(path)) {
                status = 404;
                body = "Route inconnue\n";
                contentType = "text/plain; charset=UTF-8";
            } else if (!"GET".equals(method)) {
                status = 405;
                exchange.getResponseHeaders().set("Allow", "GET");
                body = "Méthode non autorisée\n";
                contentType = "text/plain; charset=UTF-8";
            } else {
                if (artificialLatencyMs > 0L && SLOW_ELIGIBLE_ROUTES.contains(expectedRoute)) {
                    sleepMillis(artificialLatencyMs);
                }
                body = bodySupplier.get();
            }

            byte[] payload = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", contentType);
            exchange.getResponseHeaders().set("X-App-Version", appVersion);
            exchange.getResponseHeaders().set("X-App-Variant", appVariant);
            exchange.sendResponseHeaders(status, payload.length);
            exchange.getResponseBody().write(payload);
            double durationSeconds = (System.nanoTime() - startNanos) / 1_000_000_000.0;
            String recordedRoute = expectedRoute.equals(path) ? expectedRoute : "/unknown";
            recordMetrics(appVersion, appVariant, method, recordedRoute, status, durationSeconds);
            recorded = true;
        } finally {
            if (!recorded) {
                double durationSeconds = (System.nanoTime() - startNanos) / 1_000_000_000.0;
                String recordedRoute = expectedRoute.equals(path) ? expectedRoute : "/unknown";
                recordMetrics(appVersion, appVariant, method, recordedRoute, status, durationSeconds);
            }
        }
    }

    private static void serveMetrics(HttpExchange exchange, String appVersion, String appVariant)
        throws IOException {
        try (exchange) {
            if (!"/metrics".equals(exchange.getRequestURI().getPath())) {
                byte[] payload = "Route inconnue\n".getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().set("Content-Type", "text/plain; charset=UTF-8");
                exchange.sendResponseHeaders(404, payload.length);
                exchange.getResponseBody().write(payload);
                return;
            }
            if (!"GET".equals(exchange.getRequestMethod())) {
                byte[] payload = "Méthode non autorisée\n".getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().set("Allow", "GET");
                exchange.getResponseHeaders().set("Content-Type", "text/plain; charset=UTF-8");
                exchange.sendResponseHeaders(405, payload.length);
                exchange.getResponseBody().write(payload);
                return;
            }

            byte[] payload = renderMetrics(appVersion, appVariant).getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "text/plain; version=0.0.4; charset=utf-8");
            exchange.getResponseHeaders().set("X-App-Version", appVersion);
            exchange.getResponseHeaders().set("X-App-Variant", appVariant);
            exchange.sendResponseHeaders(200, payload.length);
            exchange.getResponseBody().write(payload);
        }
    }

    private static void recordMetrics(
        String version,
        String variant,
        String method,
        String route,
        int status,
        double durationSeconds
    ) {
        var reqKey = new RequestKey(version, variant, method, route, Integer.toString(status));
        REQUEST_COUNTS.computeIfAbsent(reqKey, ignored -> new LongAdder()).increment();

        var durKey = new DurationKey(version, variant, method, route);
        DURATION_HISTOGRAMS.computeIfAbsent(durKey, ignored -> new DurationHistogram())
            .observe(durationSeconds);
    }

    private static String renderMetrics(String appVersion, String appVariant) {
        var sb = new StringBuilder(4096);

        sb.append("# HELP code212_app_info Static application version and variant information.\n");
        sb.append("# TYPE code212_app_info gauge\n");
        sb.append("code212_app_info{app=\"reservations\",version=\"")
            .append(escapeLabel(appVersion))
            .append("\",variant=\"")
            .append(escapeLabel(appVariant))
            .append("\"} 1\n");

        sb.append("# HELP code212_http_requests_total Total HTTP requests handled by the reservations service.\n");
        sb.append("# TYPE code212_http_requests_total counter\n");
        REQUEST_COUNTS.entrySet().stream()
            .sorted((a, b) -> a.getKey().compareTo(b.getKey()))
            .forEach(entry -> {
                RequestKey k = entry.getKey();
                sb.append("code212_http_requests_total{app=\"reservations\",version=\"")
                    .append(escapeLabel(k.version))
                    .append("\",variant=\"")
                    .append(escapeLabel(k.variant))
                    .append("\",method=\"")
                    .append(escapeLabel(k.method))
                    .append("\",route=\"")
                    .append(escapeLabel(k.route))
                    .append("\",status=\"")
                    .append(escapeLabel(k.status))
                    .append("\"} ")
                    .append(entry.getValue().sum())
                    .append('\n');
            });

        sb.append("# HELP code212_http_request_duration_seconds HTTP request latency histogram in seconds.\n");
        sb.append("# TYPE code212_http_request_duration_seconds histogram\n");
        DURATION_HISTOGRAMS.entrySet().stream()
            .sorted((a, b) -> a.getKey().compareTo(b.getKey()))
            .forEach(entry -> {
                DurationKey k = entry.getKey();
                DurationHistogram h = entry.getValue();
                String baseLabels = "app=\"reservations\",version=\"" + escapeLabel(k.version)
                    + "\",variant=\"" + escapeLabel(k.variant)
                    + "\",method=\"" + escapeLabel(k.method)
                    + "\",route=\"" + escapeLabel(k.route) + "\"";
                long cumulative = 0L;
                for (int i = 0; i < DURATION_BUCKETS_SECONDS.length; i++) {
                    cumulative += h.bucketCounts[i].sum();
                    sb.append("code212_http_request_duration_seconds_bucket{")
                        .append(baseLabels)
                        .append(",le=\"")
                        .append(formatDouble(DURATION_BUCKETS_SECONDS[i]))
                        .append("\"} ")
                        .append(cumulative)
                        .append('\n');
                }
                long totalCount = h.count.sum();
                sb.append("code212_http_request_duration_seconds_bucket{")
                    .append(baseLabels)
                    .append(",le=\"+Inf\"} ")
                    .append(totalCount)
                    .append('\n');
                sb.append("code212_http_request_duration_seconds_sum{")
                    .append(baseLabels)
                    .append("} ")
                    .append(formatDouble(h.sumSeconds.sum()))
                    .append('\n');
                sb.append("code212_http_request_duration_seconds_count{")
                    .append(baseLabels)
                    .append("} ")
                    .append(totalCount)
                    .append('\n');
            });

        return sb.toString();
    }

    private static void sleepMillis(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    private static String envOrDefault(String name, String defaultValue) {
        String value = System.getenv(name);
        return (value == null || value.isBlank()) ? defaultValue : value;
    }

    private static long parseLongOrDefault(String value, long defaultValue) {
        try {
            return Math.max(0L, Long.parseLong(value.trim()));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    private static String escapeLabel(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n");
    }

    private static String escapeJson(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"");
    }

    private static String formatDouble(double value) {
        return String.format(java.util.Locale.ROOT, "%.6f", value)
            .replaceAll("0+$", "")
            .replaceAll("\\.$", "");
    }

    private record RequestKey(
        String version,
        String variant,
        String method,
        String route,
        String status
    ) implements Comparable<RequestKey> {
        @Override
        public int compareTo(RequestKey o) {
            int c = version.compareTo(o.version);
            if (c != 0) return c;
            c = variant.compareTo(o.variant);
            if (c != 0) return c;
            c = method.compareTo(o.method);
            if (c != 0) return c;
            c = route.compareTo(o.route);
            if (c != 0) return c;
            return status.compareTo(o.status);
        }
    }

    private record DurationKey(
        String version,
        String variant,
        String method,
        String route
    ) implements Comparable<DurationKey> {
        @Override
        public int compareTo(DurationKey o) {
            int c = version.compareTo(o.version);
            if (c != 0) return c;
            c = variant.compareTo(o.variant);
            if (c != 0) return c;
            c = method.compareTo(o.method);
            if (c != 0) return c;
            return route.compareTo(o.route);
        }
    }

    private static final class DurationHistogram {
        final LongAdder[] bucketCounts;
        final LongAdder count = new LongAdder();
        final DoubleAdder sumSeconds = new DoubleAdder();

        DurationHistogram() {
            this.bucketCounts = new LongAdder[DURATION_BUCKETS_SECONDS.length];
            Arrays.setAll(this.bucketCounts, ignored -> new LongAdder());
        }

        void observe(double durationSeconds) {
            count.increment();
            sumSeconds.add(durationSeconds);
            for (int i = 0; i < DURATION_BUCKETS_SECONDS.length; i++) {
                if (durationSeconds <= DURATION_BUCKETS_SECONDS[i]) {
                    bucketCounts[i].increment();
                    return;
                }
            }
        }
    }
}
