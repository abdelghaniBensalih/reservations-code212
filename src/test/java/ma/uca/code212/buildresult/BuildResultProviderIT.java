package ma.uca.code212.buildresult;

import au.com.dius.pact.provider.junit5.HttpTestTarget;
import au.com.dius.pact.provider.junit5.PactVerificationContext;
import au.com.dius.pact.provider.junit5.PactVerificationInvocationContextProvider;
import au.com.dius.pact.provider.junitsupport.Provider;
import au.com.dius.pact.provider.junitsupport.State;
import au.com.dius.pact.provider.junitsupport.loader.PactFolder;
import java.io.IOException;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.TestTemplate;
import org.junit.jupiter.api.extension.ExtendWith;

@Provider("build-result-provider")
@PactFolder("target/pacts")
class BuildResultProviderIT {
    private static BuildResultProviderServer server;

    @BeforeAll
    static void startProvider() throws IOException {
        server = new BuildResultProviderServer(
            Boolean.getBoolean("pact.provider.omitCommit"));
        server.start();
    }

    @AfterAll
    static void stopProvider() {
        if (server != null) {
            server.close();
        }
    }

    @State("a build result exists")
    public void buildResultExists() {
    }

    @BeforeEach
    void configureTarget(PactVerificationContext context) {
        context.setTarget(new HttpTestTarget("127.0.0.1", server.port()));
    }

    @TestTemplate
    @ExtendWith(PactVerificationInvocationContextProvider.class)
    void verifyPact(PactVerificationContext context) {
        context.verifyInteraction();
    }
}