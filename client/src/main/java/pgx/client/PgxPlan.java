package pgx.client;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.List;
import java.util.Map;

/**
 * Java mirror of POST /plan (pgx/plan.py, plan schema 1.0).
 *
 * Kept apart from {@link PgxReport} because the two contracts version
 * separately: the report is what CPIC says and is still schema 1.1, the plan
 * is derived from it by a weighted model defined in pgx/plan.py.
 *
 * Nothing here is a guideline. Every number carries the terms that produced
 * it, and the interface is expected to show them rather than the total alone.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record PgxPlan(
    @JsonProperty("plan_schema") String planSchema,
    PgxReport report,
    Plan plan) {

    /** The plan shape this client was written against. */
    public static final String SUPPORTED_SCHEMA = "1.1";

    public boolean schemaSupported() {
        return SUPPORTED_SCHEMA.equals(planSchema);
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Plan(
        Map<String, Conversion> phenoconversion,
        List<Entry> current,
        @JsonProperty("not_covered") List<String> notCovered,
        Map<String, Double> weights,
        String disclaimer) {

        /** Genes whose effective phenotype differs from the one genotyped. */
        public List<String> convertedGenes() {
            return phenoconversion == null ? List.of()
                    : phenoconversion.entrySet().stream()
                        .filter(entry -> entry.getValue() != null && entry.getValue().converted())
                        .map(Map.Entry::getKey)
                        .sorted()
                        .toList();
        }
    }

    /**
     * What a co-prescribed inhibitor does to a genotyped phenotype.
     *
     * A patient genotyped Normal who is taking a strong inhibitor behaves as a
     * Poor metabolizer. Render {@code observed} and {@code effective} together:
     * showing only one of them is the error this exists to expose.
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Conversion(
        String observed,
        String effective,
        boolean converted,
        @JsonProperty("caused_by") List<String> causedBy,
        String strength) {}

    /**
     * One medication in the plan.
     *
     * {@code recommendation} and {@code implications} are CPIC's own words and
     * are the only citable text on the card; {@code assessment} is this
     * project's arithmetic. An interface that blurs the two has missed the
     * point. Either may be null where CPIC declined to advise.
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Entry(
        String drug,
        String classification,
        String population,
        @JsonProperty("guideline_url") String guidelineUrl,
        String recommendation,
        String implications,
        Assessment assessment,
        List<String> alternatives) {

        /** True where CPIC published dosing or selection advice for this pairing. */
        public boolean hasGuidance() {
            return recommendation != null && !recommendation.isBlank();
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Assessment(
        double total,
        List<Term> terms,
        boolean unknown,
        String source) {

        /** True where the guideline declined to advise. The score is then built
         *  from the other terms only, and must never read as a cleared drug. */
        public boolean abstained() {
            return unknown;
        }
    }

    /** One line of the ledger: what was counted, how much it added, and why. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Term(
        String name,
        double value,
        String note) {}

    /** Request body for POST /plan. Null means unset, as in PgxReport.Request. */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record Request(
        Map<String, String> diplotypes,
        List<String> medications,
        List<String> drugs,
        @JsonProperty("specific_only") Boolean specificOnly) {

        public Request(Map<String, String> diplotypes, List<String> medications) {
            this(diplotypes, medications, null, null);
        }
    }
}
