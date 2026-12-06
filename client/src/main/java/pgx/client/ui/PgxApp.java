package pgx.client.ui;

import javafx.application.Application;
import javafx.application.Platform;
import javafx.concurrent.Task;
import javafx.geometry.Pos;
import javafx.scene.Scene;
import javafx.scene.control.Button;
import javafx.scene.control.ComboBox;
import javafx.scene.control.Label;
import javafx.scene.control.ScrollPane;
import javafx.scene.image.ImageView;
import javafx.scene.layout.BorderPane;
import javafx.scene.layout.HBox;
import javafx.scene.layout.Priority;
import javafx.scene.layout.Region;
import javafx.scene.layout.VBox;
import javafx.stage.Stage;

import pgx.client.EngineProcess;
import pgx.client.HttpPgxEngine;
import pgx.client.PgxEngine;
import pgx.client.PgxPlan;
import pgx.client.PgxReport;
import pgx.client.StubPgxEngine;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * CYPGx Engine — a reader for one patient's report.
 *
 * Educational use only. Not clinical decision support.
 *
 * The window depends on {@link PgxEngine} and never on a transport, so the
 * engine can be swapped between the live service and the offline stub while
 * the application is running. That switch is in the header, which makes the
 * stub a demonstrable fallback rather than a development convenience.
 *
 * Nothing here sets a colour or a font. Those live in cypgx.css.
 */
public class PgxApp extends Application {

    private static final String LIVE = "Live engine (HTTP)";
    private static final String OFFLINE = "Offline stub";

    private PgxEngine engine = new StubPgxEngine();

    /** Set on a background thread, read on the FX thread. */
    private volatile EngineProcess bundled;

    /** Where the live engine is. Replaced by the bundled engine's own port. */
    private volatile String liveUrl = "http://127.0.0.1:8000";

    private ComboBox<String> source;
    private BorderPane root;
    private DiplotypeEntry entry;
    private ReportView reportView;
    private PlanView planView;
    private MedicationField medications;
    private ScrollPane scroller;
    private Button runButton;
    private Label status;

    @Override
    public void start(Stage stage) {
        reportView = new ReportView(this::openLink);

        status = new Label();
        status.getStyleClass().add("status");

        root = new BorderPane();
        root.setTop(header());
        root.setBottom(statusBar());
        root.setCenter(reportPane());
        buildEntry();

        Scene scene = new Scene(root, 1420, 940);
        Theme.apply(scene);

        stage.setTitle("CYPGx Engine — educational use only");
        stage.getIcons().addAll(Theme.appIcons());
        stage.setScene(scene);
        stage.show();

        setStatus("Offline stub. Looking for an engine…");
        loadVocabulary();
        bootstrapEngine();
    }

    @Override
    public void stop() {
        EngineProcess started = bundled;
        
        if (started != null) {
            started.close();
        }
    }

    /**
     * Finds an engine without being asked.
     *
     * A distribution ships one beside the application, and starting it is the
     * difference between an application and a thing that needs a terminal
     * open next to it. Failing that, something may already be listening on
     * the default port, which is the development case. Failing both, the stub
     * stands and the application still opens.
     */
    private void bootstrapEngine() {
        Task<String> task = new Task<>() {
            @Override
            protected String call() throws Exception {
                Path executable = EngineProcess.locate();

                if (executable != null) {
                    EngineProcess started = EngineProcess.start(executable);
                    bundled = started;
                    return started.baseUrl();
                }
                return new HttpPgxEngine(liveUrl).healthy() ? liveUrl : null;
            }
        };
        task.setOnSucceeded(event -> {
            String url = task.getValue();

            if (url == null) {
                setStatus("Offline stub. No engine found, so nothing is contacted.");
                return;
            }
            liveUrl = url;
            engine = new HttpPgxEngine(url);

            buildEntry();
            loadVocabulary();
            selectQuietly(LIVE);
            setStatus(bundled == null
                    ? "Live engine at " + url + "."
                    : "Engine started at " + url + ".");
        });
        task.setOnFailed(event -> {
            Throwable error = task.getException();
            setError((error == null ? "The engine could not be started." : error.getMessage())
                    + " Staying on the offline stub.");
        });
        run(task);
    }

    /** Moves the dropdown without re-entering switchEngine. */
    private void selectQuietly(String choice) {
        source.setOnAction(null);
        source.getSelectionModel().select(choice);
        source.setOnAction(event -> switchEngine(source.getValue()));
    }

    private Region header() {
        Label title = new Label("CYPGX_ENGINE");
        title.getStyleClass().add("app-title");

        Label subtitle = new Label("CPIC guideline lookup · educational use only");
        subtitle.getStyleClass().add("app-subtitle");

        VBox naming = new VBox(1, title, subtitle);

        HBox branding = new HBox(14);
        branding.setAlignment(Pos.CENTER_LEFT);

        // Absent by default. See Theme.logo.
        ImageView logo = Theme.logo(34);
        if (logo != null) {
            Region divider = new Region();
            divider.getStyleClass().add("brand-divider");
            branding.getChildren().addAll(logo, divider);
        }
        branding.getChildren().add(naming);

        source = new ComboBox<>();
        source.getItems().addAll(OFFLINE, LIVE);
        source.getSelectionModel().select(OFFLINE);
        source.setOnAction(event -> switchEngine(source.getValue()));

        medications = new MedicationField();
        medications.setPrefWidth(340);

        runButton = new Button("Run report");
        runButton.getStyleClass().add("primary");
        runButton.setDisable(true);
        runButton.setOnAction(event -> runReport());

        HBox bar = new HBox(14, branding, grow(), medications, source, runButton);
        bar.getStyleClass().add("shell-header");
        bar.setAlignment(Pos.CENTER_LEFT);

        return bar;
    }

    private Region reportPane() {
        planView = new PlanView(this::openLink);

        VBox stack = new VBox(18, planView, reportView);
        scroller = new ScrollPane(stack);
        scroller.setFitToWidth(true);

        return scroller;
    }

    /**
     * Put a new result at its own beginning.
     *
     * A second run otherwise lands wherever the last one was left, which for
     * a long report is somewhere in the middle of the previous patient's
     * drugs — the new content is there, but the reader is looking at the
     * wrong part of it and has no cue that anything changed. Deferred by one
     * pulse because the pane has not laid the new content out yet when the
     * task's handler runs, and setting vvalue before that does nothing.
     */
    private void scrollToTop() {
        if (scroller != null) {
            Platform.runLater(() -> scroller.setVvalue(0));
        }
    }

    private Region statusBar() {
        // "BMI 530 · Stony Brook University" read as a maker's mark. It is
        // coursework, and the status bar should not imply otherwise.
        Label attribution = new Label("BMI 530 coursework · not a Stony Brook product");
        attribution.getStyleClass().add("attribution");

        HBox bar = new HBox(status, grow(), attribution);
        bar.getStyleClass().add("status-bar");
        bar.setAlignment(Pos.CENTER_LEFT);

        return bar;
    }

    /**
     * Ask the engine which drugs it covers, for the medication box to complete
     * against.
     *
     * Advisory only, so a failure is silent: the field falls back to free text
     * and the report is unaffected. Nothing here blocks a run.
     */
    private void loadVocabulary() {
        PgxEngine current = engine;
        Task<List<String>> task = new Task<>() {
            @Override
            protected List<String> call() throws Exception {
                return current.drugs().stream()
                        .map(PgxReport.DrugSummary::drug)
                        .toList();
            }
        };
        task.setOnSucceeded(event -> medications.setVocabulary(task.getValue()));
        task.setOnFailed(event -> medications.setVocabulary(List.of()));
        run(task);
    }

    private void buildEntry() {
        entry = new DiplotypeEntry(engine, this::setError);
        entry.setOnChange(() -> runButton.setDisable(!entry.hasSelection()));
        runButton.setDisable(true);
        root.setLeft(entry);
    }

    private void switchEngine(String choice) {
        if (LIVE.equals(choice)) {
            HttpPgxEngine live = new HttpPgxEngine(liveUrl);
            Task<Boolean> probe = new Task<>() {
                @Override
                protected Boolean call() {
                    return live.healthy();
                }
            };
            probe.setOnSucceeded(event -> {
                if (Boolean.TRUE.equals(probe.getValue())) {
                    engine = live;
                    buildEntry();
                    loadVocabulary();
                    setStatus("Live engine at " + live.baseUrl() + ".");
                } else {
                    setError("No engine answered at " + live.baseUrl()
                        + ". Staying on the offline stub.");
                }
            });
            run(probe);
        } else {
            engine = new StubPgxEngine();
            buildEntry();
            loadVocabulary();
            setStatus("Offline stub.");
        }
    }

    private void runReport() {
        Map<String, String> diplotypes = entry.diplotypes();

        if (diplotypes.isEmpty()) {
            setError("Choose a diplotype for at least one gene first.");
            return;
        }
        setStatus("Running…");

        List<String> taking = parseMedications(medications.getText());
        PgxEngine current = engine;

        // With no medications there is nothing to derive a plan from, so the
        // request stays the plain report it has always been
        if (taking.isEmpty()) {
            Task<PgxReport> task = new Task<>() {
                @Override
                protected PgxReport call() throws Exception {
                    return current.report(diplotypes, null);
                }
            };
            task.setOnSucceeded(event -> {
                PgxReport report = task.getValue();
                planView.clear();
                reportView.show(report);
                scrollToTop();
                setStatus(describe(report));
            });
            task.setOnFailed(event -> failed(task, "The report could not be produced."));
            run(task);
            return;
        }

        Task<PgxPlan> task = new Task<>() {
            @Override
            protected PgxPlan call() throws Exception {
                return current.plan(diplotypes, taking);
            }
        };
        task.setOnSucceeded(event -> {
            PgxPlan envelope = task.getValue();
            reportView.show(envelope.report());
            planView.show(envelope);
            scrollToTop();
            setStatus(describe(envelope.report()) + " · plan over " + taking.size() + " medication(s)");
        });
        task.setOnFailed(event -> failed(task, "The plan could not be produced."));
        run(task);
    }

    private void failed(Task<?> task, String headline) {
        Throwable error = task.getException();
        String message = error == null ? "Unknown error." : error.getMessage();

        planView.clear();
        reportView.showMessage(headline + "\n\n" + message);
        scrollToTop();
        setError(message);
    }

    private static List<String> parseMedications(String text) {
        if (text == null || text.isBlank()) {
            return List.of();
        }

        List<String> names = new ArrayList<>();

        for (String part : text.split(",")) {
            String name = part.trim();

            if (!name.isEmpty()) {
                names.add(name);
            }
        }
        return names;
    }

    private String describe(PgxReport report) {
        long resolved = report.genes() == null ? 0 : report.genes().stream().filter(PgxReport.GeneResult::resolved).count();
        long abstentions = report.drugs() == null ? 0 : report.drugs().stream().filter(PgxReport.DrugRecommendation::isAbstention).count();

        int genes = report.genes() == null ? 0 : report.genes().size();
        int drugs = report.drugs() == null ? 0 : report.drugs().size();

        return resolved + " of " + genes + " genes resolved · " + drugs + " drugs · " + abstentions + " where the guideline declines to advise";
    }

    private void openLink(String url) {
        try {
            getHostServices().showDocument(url);
        } catch (Exception e) {
            setError("Could not open " + url);
        }
    }

    private void setStatus(String message) {
        Platform.runLater(() -> {
            status.setText(message);
            status.getStyleClass().setAll("status");
        });
    }

    private void setError(String message) {
        Platform.runLater(() -> {
            status.setText(message);
            status.getStyleClass().setAll("status-error");
        });
    }

    private static Region grow() {
        Region spacer = new Region();
        HBox.setHgrow(spacer, Priority.ALWAYS);
        return spacer;
    }

    private static void run(Task<?> task) {
        Thread thread = new Thread(task);
        thread.setDaemon(true);
        thread.start();
    }

    public static void main(String[] args) {
        /*
         * Greyscale text, set here because Prism reads this when the render
         * pipeline starts — before start() runs — so neither the stylesheet
         * nor anything later can change it. A stylesheet cannot do it at all:
         * -fx-font-smoothing-type belongs to javafx.scene.text.Text, and a
         * Labeled never consults it, which is nearly every string on screen.
         *
         * LCD subpixel antialiasing is tuned for dark text on a light
         * background. Inverted, it fringes the stems with colour and reads as
         * harsh. Setting it here rather than in a launcher covers javafx:run,
         * the portable jar and the packaged application alike.
         *
         * An explicit -Dprism.lcdtext on the command line still wins.
         */
        if (System.getProperty("prism.lcdtext") == null) {
            System.setProperty("prism.lcdtext", "false");
        }
        launch(args);
    }
}
