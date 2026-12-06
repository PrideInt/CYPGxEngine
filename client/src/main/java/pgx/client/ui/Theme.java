package pgx.client.ui;

import javafx.scene.Scene;
import javafx.scene.image.Image;
import javafx.scene.image.ImageView;
import javafx.scene.text.Font;

import java.io.InputStream;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;

/**
 * Loads the bundled typefaces and the stylesheet.
 *
 * One family, four faces. The fonts are bundled rather than named and hoped
 * for, because Cascadia Mono is only sometimes installed. SIL OFL 1.1 — see
 * resources/fonts/NOTICE.txt.
 *
 * Courier Prime was here only because it was the one bundled face with a drawn
 * italic, which dragged a screenplay typeface into 11px chrome it was never
 * cut for. Cascadia ships an italic; it just had not been bundled.
 *
 * Nothing here throws. If a font is missing the UI falls back to the platform
 * monospace and stays usable, which is worth more than a clean failure.
 */
public final class Theme {

    private static final String STYLESHEET = "/cypgx.css";

    private static final String[] FONTS = {
            "/fonts/CascadiaMono-Regular.ttf",
            "/fonts/CascadiaMono-Bold.ttf",
            "/fonts/CascadiaMono-Italic.ttf",
            "/fonts/CascadiaMono-BoldItalic.ttf"
    };

    /**
     * The shield alone, then the full lock-up as a fallback.
     *
     * The header draws this around 34 pixels tall. The full mark is 1130x246
     * and carries two lines of type, the smaller of which lands at about four
     * pixels — below any size resampling can rescue, so it arrives as a smear
     * whatever the filtering. The shield survives the reduction because it is
     * a shape rather than lettering, and CYPGX_ENGINE beside it is already
     * doing the work the wordmark was doing badly.
     */
    private static final String[] LOGOS = {
            "/brand/logo-mark.png",
            "/brand/logo.png"
    };

    /** Window and taskbar icon. Several sizes: the OS picks the nearest and
     *  scales badly from a single large one. */
    private static final String[] ICONS = {
            "/brand/icon-16.png",
            "/brand/icon-32.png",
            "/brand/icon-48.png",
            "/brand/icon-64.png",
            "/brand/icon-128.png",
            "/brand/icon-256.png"
    };

    private static boolean fontsLoaded;

    private Theme() {
    }

    /** Every icon size that loaded. Empty means JavaFX keeps its default. */
    public static List<Image> appIcons() {
        List<Image> icons = new ArrayList<>();

        for (String path : ICONS) {
            try (InputStream in = Theme.class.getResourceAsStream(path)) {
                if (in == null) {
                    continue;
                }
                Image image = new Image(in);
                
                if (!image.isError()) {
                    icons.add(image);
                }
            } catch (Exception e) { }
        }
        return icons;
    }

    /**
     * An institutional mark, if one has been placed in resources/brand/.
     *
     * Returns null when there is none, which is the default: the app ships
     * without a logo and the header lays out without it. Supplying one is a
     * decision for whoever builds it, and carries a claim — that the body on
     * the mark is content to be associated with an unvalidated educational
     * tool. The attribution line in the status bar states authorship without
     * making that claim, which is usually what is actually wanted.
     */
    public static ImageView logo(double height) {
        for (String path : LOGOS) {
            ImageView view = logoFrom(path, height);

            if (view != null) {
                return view;
            }
        }
        return null;
    }

    private static ImageView logoFrom(String path, double height) {
        try (InputStream in = Theme.class.getResourceAsStream(path)) {
            if (in == null) {
                return null;
            }
            // Decode to roughly the size it will be drawn at. The assets are
            // several hundred pixels tall and the header shows one at 34, and
            // asking ImageView to take that reduction in a single bilinear
            // step samples far too few source pixels — which is what made the
            // mark look ragged. Decoding area-averages instead, and decoding
            // at 3x leaves enough detail to stay sharp on a HiDPI display,
            // where 34 logical pixels are 51 or 68 real ones.
            Image image = new Image(in, 0, height * 3, true, true);

            if (image.isError()) {
                System.err.println(path + " could not be decoded; ignoring it.");
                return null;
            }
            ImageView view = new ImageView(image);
            view.setPreserveRatio(true);
            view.setFitHeight(height);
            view.setSmooth(true);
            return view;
        } catch (Exception e) {
            return null;
        }
    }

    public static void apply(Scene scene) {
        loadFonts();

        URL sheet = Theme.class.getResource(STYLESHEET);
        if (sheet == null) {
            System.err.println("cypgx.css is not on the classpath; using JavaFX defaults.");
            return;
        }
        scene.getStylesheets().add(sheet.toExternalForm());
    }

    private static synchronized void loadFonts() {
        if (fontsLoaded) {
            return;
        }
        fontsLoaded = true;

        for (String path : FONTS) {
            try (InputStream in = Theme.class.getResourceAsStream(path)) {
                if (in == null) {
                    System.err.println("Font not on the classpath: " + path);
                } else if (Font.loadFont(in, 12) == null) {
                    System.err.println("Font rejected by JavaFX: " + path);
                }
            } catch (Exception e) {
                System.err.println("Font failed to load: " + path + " — " + e.getMessage());
            }
        }
    }
}
