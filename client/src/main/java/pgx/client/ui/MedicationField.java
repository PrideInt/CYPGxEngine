package pgx.client.ui;

import javafx.geometry.Side;
import javafx.scene.control.ContextMenu;
import javafx.scene.control.CustomMenuItem;
import javafx.scene.control.Label;
import javafx.scene.control.MenuItem;
import javafx.scene.control.TextField;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Locale;

/**
 * The medication box, completing against the drugs the engine actually covers.
 *
 * The engine answers for 29 drugs. Without that vocabulary in front of them a
 * reader has to run a report first just to learn which names are recognised,
 * and a misspelling comes back silently as not_covered rather than as a
 * mistake. The list is advisory, never binding: the field stays plain text, so
 * a drug CPIC does not cover can still be entered and still reported as
 * uncovered, which is a true answer about the guideline's scope
 */
public class MedicationField extends TextField {

    private static final int MAX_SUGGESTIONS = 8;
    private static final int MIN_PREFIX = 2;

    private final ContextMenu suggestions = new ContextMenu();

    private List<String> vocabulary = List.of();
    private List<String> showing = List.of();

    private boolean completing;

    public MedicationField() {
        setPromptText("current medications, comma separated");
        suggestions.setAutoHide(true);

        textProperty().addListener((property, before, after) -> {
            if (!completing) {
                suggest(after);
            }
        });

        focusedProperty().addListener((property, was, now) -> {
            if (!now) {
                suggestions.hide();
            }
        });
    }

    /**
     * Supply the names to complete against, or nothing to turn completion off.
     *
     * Fed from GET /drugs. A failed call passes an empty list and the field
     * degrades to what it was before: a plain text box.
     */
    public void setVocabulary(Collection<String> names) {
        List<String> cleaned = new ArrayList<>();

        if (names != null) {
            for (String name : names) {
                if (name != null && !name.isBlank()) {
                    cleaned.add(name.trim().toLowerCase(Locale.ROOT));
                }
            }
        }
        cleaned.sort(String::compareTo);
        vocabulary = List.copyOf(cleaned);

        if (vocabulary.isEmpty()) {
            suggestions.hide();
        }
    }

    public boolean hasVocabulary() {
        return !vocabulary.isEmpty();
    }

    private void suggest(String text) {
        String token = currentToken(text);

        if (vocabulary.isEmpty() || token.length() < MIN_PREFIX) {
            suggestions.hide();
            return;
        }

        List<String> already = typedAlready(text);
        List<String> matches = new ArrayList<>();

        for (String name : vocabulary) {
            if (name.startsWith(token) && !already.contains(name)) {
                matches.add(name);
            }

            if (matches.size() == MAX_SUGGESTIONS) {
                break;
            }
        }

        if (matches.isEmpty() || (matches.size() == 1 && matches.get(0).equals(token))) {
            suggestions.hide();
            return;
        }
        if (!matches.equals(showing)) {
            showing = List.copyOf(matches);
            suggestions.getItems().setAll(itemsFor(matches));
        }
        if (!suggestions.isShowing()) {
            suggestions.show(this, Side.BOTTOM, 0, 0);
        }
    }

    private List<MenuItem> itemsFor(List<String> matches) {
        List<MenuItem> items = new ArrayList<>();

        for (String name : matches) {
            Label label = new Label(name);
            label.getStyleClass().add("suggestion");

            CustomMenuItem item = new CustomMenuItem(label, true);
            item.setOnAction(event -> complete(name));
            items.add(item);
        }
        return items;
    }

    /** Replaces the token under the caret, leaving the names before it alone. */
    private void complete(String name) {
        String text = getText() == null ? "" : getText();
        int comma = text.lastIndexOf(',');
        String head = comma < 0 ? "" : text.substring(0, comma + 1) + " ";

        completing = true;
        setText(head + name + ", ");
        completing = false;

        positionCaret(getText().length());
        showing = List.of();
        suggestions.hide();
    }

    private static String currentToken(String text) {
        if (text == null) {
            return "";
        }
        int comma = text.lastIndexOf(',');

        return text.substring(comma + 1).trim().toLowerCase(Locale.ROOT);
    }

    /** Names already committed, so the list never offers a duplicate. */
    private static List<String> typedAlready(String text) {
        List<String> names = new ArrayList<>();
        int comma = text == null ? -1 : text.lastIndexOf(',');

        if (comma < 0) {
            return names;
        }

        for (String part : text.substring(0, comma).split(",")) {
            String name = part.trim().toLowerCase(Locale.ROOT);

            if (!name.isEmpty()) {
                names.add(name);
            }
        }
        return names;
    }
}
