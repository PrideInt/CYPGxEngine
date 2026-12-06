package pgx.client.ui;

import javafx.geometry.Insets;
import javafx.geometry.Pos;
import javafx.scene.control.Hyperlink;
import javafx.scene.control.Label;
import javafx.scene.layout.ColumnConstraints;
import javafx.scene.layout.GridPane;
import javafx.scene.layout.HBox;
import javafx.scene.layout.Priority;
import javafx.scene.layout.Region;
import javafx.scene.layout.VBox;

import pgx.client.PgxPlan;

import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

/**
 * Renders a derived review of the medications the reader supplied.
 *
 * The score is never shown on its own. Every entry carries the terms that
 * produced it, because a bare number next to a drug name is the thing this
 * project exists to argue against.
 */
public class PlanView extends VBox {

    private final Consumer<String> onOpenLink;

    public PlanView(Consumer<String> onOpenLink) {
        this.onOpenLink = onOpenLink;
        getStyleClass().add("report");
        setSpacing(14);
        setVisible(false);
        setManaged(false);
    }

    public void clear() {
        getChildren().clear();
        setVisible(false);
        setManaged(false);
    }

    public void show(PgxPlan envelope) {
        getChildren().clear();
        setVisible(true);
        setManaged(true);

        if (!envelope.schemaSupported()) {
            getChildren().add(banner(
                "This engine speaks plan schema " + envelope.planSchema()
                        + "; this client expects " + PgxPlan.SUPPORTED_SCHEMA
                        + ". The plan below may be read wrongly.", "error"));
        }

        PgxPlan.Plan plan = envelope.plan();

        if (plan == null) {
            getChildren().add(wrap(styled(new Label("The engine returned no plan."), "empty-body")));
            return;
        }

        getChildren().add(heading("MEDICATION REVIEW — DERIVED, NOT GUIDELINE"));

        for (String gene : plan.convertedGenes()) {
            PgxPlan.Conversion conversion = plan.phenoconversion().get(gene);

            getChildren().add(banner(
                    gene + " was genotyped " + nullSafe(conversion.observed())
                            + " but behaves as " + nullSafe(conversion.effective())
                            + ": " + String.join(", ", safe(conversion.causedBy()))
                            + " in the medication list inhibits it.", "warn"));
        }

        if (plan.current() == null || plan.current().isEmpty()) {
            getChildren().add(wrap(styled(new Label(
                    "None of the listed medications are covered by this knowledge base."),
                    "empty-body")));
        }

        for (PgxPlan.Entry entry : safe(plan.current())) {
            getChildren().add(entryCard(entry));
        }

        if (plan.notCovered() != null && !plan.notCovered().isEmpty()) {
            getChildren().add(wrap(styled(new Label(
                    "Not covered by this knowledge base: "
                            + String.join(", ", plan.notCovered())),
                    "empty-aside")));
        }

        getChildren().add(rule());
        getChildren().add(wrap(styled(new Label(weightLine(plan.weights())), "legend")));
        getChildren().add(wrap(styled(new Label(nullSafe(plan.disclaimer())), "disclaimer")));
    }

    private Region entryCard(PgxPlan.Entry entry) {
        Label name = styled(new Label(nullSafe(entry.drug())), "drug-name");

        HBox top = new HBox(10, name, grow());
        top.getChildren().addAll(badges(entry));
        top.setAlignment(Pos.CENTER_LEFT);

        VBox box = new VBox(8, top);
        box.getStyleClass().add("card");

        String population = entry.population() == null ? "" : entry.population().trim();
        String meta = "CPIC " + nullSafe(entry.classification());

        if (!population.isEmpty() && !population.equalsIgnoreCase("general")) {
            meta = meta + "   ·   " + population;
        }
        box.getChildren().add(styled(new Label(meta), "drug-meta"));
        box.getChildren().add(guidance(entry));

        // The ledger is the output. A reader who disagrees with the score can see which term they disagree with
        box.getChildren().add(styled(new Label("DERIVED SCORE — NOT PART OF THE GUIDELINE"),
                "block-heading"));
        GridPane ledger = grid();
        int row = 0;

        for (PgxPlan.Term term : safe(entry.assessment() == null ? null : entry.assessment().terms())) {
            ledger.add(styled(new Label(nullSafe(term.name())), "field-name"), 0, row);
            ledger.add(styled(new Label(String.format("%+.2f", term.value())), "field-value"), 1, row);
            ledger.add(wrap(styled(new Label(nullSafe(term.note())), "field-value")), 2, row);
            row++;
        }

        if (row > 0 && abstained(entry)) {
            ledger.add(styled(new Label("total"), "field-name"), 0, row);
            ledger.add(styled(absent(new Label("\u2014")), "field-value"), 1, row);
            ledger.add(wrap(styled(new Label(
                    "not totalled: the classification term is undefined, so these "
                    + "terms do not sum to anything comparable with a scored drug"),
                    "field-value")), 2, row);
        } else if (row > 0) {
            ledger.add(styled(new Label("total"), "field-name"), 0, row);
            ledger.add(styled(new Label(String.format("%.2f", score(entry))), "field-value"), 1, row);
            ledger.add(wrap(styled(new Label("sum of the terms above"), "field-value")), 2, row);
        }
        box.getChildren().add(ledger);

        if (entry.alternatives() != null && !entry.alternatives().isEmpty()) {
            box.getChildren().add(wrap(styled(new Label(
                    "Same-class candidates to discuss: "
                            + String.join(", ", entry.alternatives())),
                    "drug-summary")));
        }
        return box;
    }

    /**
     * CPIC's own words, set apart from everything this project derived.
     *
     * The recommendation is the only text on the card that can be checked
     * against a published source, so it leads. Where CPIC declined to advise,
     * the block says so in the engine's voice rather than quoting the literal
     * "No recommendation" the table carries, which reads as advice at a glance.
     */
    private Region guidance(PgxPlan.Entry entry) {
        VBox box = new VBox(6);
        box.getStyleClass().add("guidance");
        box.getChildren().add(styled(new Label("WHAT CPIC SAYS"), "block-heading"));

        if (entry.hasGuidance()) {
            box.getChildren().add(wrap(styled(new Label(entry.recommendation()), "guidance-text")));
        } else {
            box.getChildren().add(wrap(styled(new Label(
                    "CPIC publishes no dosing or selection advice for this pairing."),
                    "guidance-absent")));
        }

        if (entry.implications() != null && !entry.implications().isBlank()) {
            box.getChildren().add(wrap(styled(new Label(entry.implications()), "guidance-why")));
        }

        if (onOpenLink != null && entry.guidelineUrl() != null && !entry.guidelineUrl().isBlank()) {
            Hyperlink link = new Hyperlink(entry.guidelineUrl());
            link.getStyleClass().add("link");
            link.setOnAction(event -> onOpenLink.accept(entry.guidelineUrl()));
            box.getChildren().add(link);
        }
        return box;
    }

    // An abstention gets no number. Its terms still sum to something non-zero —
    // the evidence level and the toxicity reports are known even where the
    // guideline declines to advise — and printing that total beside a scored
    // drug's would invite exactly the comparison this engine refuses to make
    private List<Label> badges(PgxPlan.Entry entry) {
        if (abstained(entry)) {
            Label abstention = styled(new Label("NO RECOMMENDATION"), "badge");
            abstention.getStyleClass().add("abstain");
            return List.of(abstention);
        }
        Label label = styled(new Label("SCORED"), "badge");
        label.getStyleClass().add("derived");

        Label total = styled(new Label(String.format("%.1f", score(entry))), "badge");
        total.getStyleClass().add("score");

        return List.of(label, total);
    }

    private static boolean abstained(PgxPlan.Entry entry) {
        return entry.assessment() != null && entry.assessment().abstained();
    }

    private static Label absent(Label label) {
        label.getStyleClass().add("absent");

        return label;
    }

    private static double score(PgxPlan.Entry entry) {
        return entry.assessment() == null ? 0.0 : entry.assessment().total();
    }

    private static String weightLine(Map<String, Double> weights) {
        if (weights == null || weights.isEmpty()) {
            return "No weights reported.";
        }

        StringBuilder text = new StringBuilder("Weights: ");
        boolean first = true;

        for (Map.Entry<String, Double> weight : weights.entrySet()) {
            if (!first) {
                text.append("   ·   ");
            }
            text.append(weight.getKey()).append(' ')
                .append(String.format("%.1f", weight.getValue()));
            first = false;
        }
        return text.toString();
    }

    private static <T> List<T> safe(List<T> values) {
        return values == null ? List.of() : values;
    }

    private static GridPane grid() {
        GridPane pane = new GridPane();
        pane.setHgap(16);
        pane.setVgap(5);

        ColumnConstraints names = new ColumnConstraints();
        names.setMinWidth(134);
        names.setPrefWidth(134);

        ColumnConstraints values = new ColumnConstraints();
        values.setMinWidth(64);

        ColumnConstraints notes = new ColumnConstraints();
        notes.setHgrow(Priority.ALWAYS);

        pane.getColumnConstraints().addAll(names, values, notes);
        return pane;
    }

    private static Label heading(String text) {
        Label label = styled(new Label(text), "report-heading");
        VBox.setMargin(label, new Insets(4, 0, 0, 0));

        return label;
    }

    private static Region banner(String text, String kind) {
        Label label = wrap(styled(new Label(text), "banner"));
        label.getStyleClass().add(kind);

        return label;
    }

    private static Region rule() {
        Region line = new Region();
        line.getStyleClass().add("rule");

        return line;
    }

    private static Region grow() {
        Region spacer = new Region();
        HBox.setHgrow(spacer, Priority.ALWAYS);

        return spacer;
    }

    private static Label styled(Label label, String styleClass) {
        label.getStyleClass().add(styleClass);

        return label;
    }

    private static Label wrap(Label label) {
        label.setWrapText(true);

        return label;
    }

    private static String nullSafe(String value) {
        return value == null || value.isBlank() ? "—" : value;
    }
}
