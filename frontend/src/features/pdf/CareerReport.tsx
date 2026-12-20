import {
  Font,
  Page,
  Text,
  View,
  Svg,
  Circle,
  Line,
} from "@react-pdf/renderer";
import reportSansUrl from "../../assets/fonts/Inter-Regular.ttf?url";
import reportSansBoldUrl from "../../assets/fonts/Inter-SemiBold.ttf?url";

Font.register({
  family: "ReportSans",
  fonts: [
    { src: reportSansUrl, fontWeight: 400 },
    { src: reportSansBoldUrl, fontWeight: 700 },
  ],
});
Font.register({ family: "ReportSans-Bold", src: reportSansBoldUrl });

export type CareerReportData = {
  role: string;
  analyzed: string;
  exported: string;
  score: number | null;
  required: {
    coverage: number | null;
    matched: string[];
    undetected: string[];
  };
   preferred: {
    coverage: number | null;
    matched: string[];
    undetected: string[];
  };
  cosine: number | null;
  version: string;
  factors: {
    name: string;
    weightPercent: number | null;
    inputPercent: number | null;
    points: number | null;
  }[];
  advice?: string;
};
const ink = "#142D2A",
  green = "#007259",
  muted = "#506663",
  line = "#D9E4E0";
const pct = (n: number | null) =>
  n == null ? "Unavailable" : n.toFixed(2) + "%";
const cap = {
  fontFamily: "ReportSans-Bold",
  fontSize: 8.5,
  letterSpacing: 1,
  color: green,
};
const row = { flexDirection: "row" as const, alignItems: "center" as const };
const border = { borderBottomWidth: 0.7, borderBottomColor: line };
export function CareerReport({ data: d }: { data: CareerReportData }) {
  return (
      <Page
        size="A4"
        style={{
          paddingHorizontal: 40,
          paddingTop: 38,
          paddingBottom: 65,
          color: ink,
          fontFamily: "ReportSans",
          fontSize: 10.5,
        }}
        >
        <View style={{ ...row, ...border, paddingBottom: 13 }}>
          <Svg width={23} height={23} viewBox="0 0 24 24">
            <Circle cx={10} cy={10} r={8} stroke={ink} strokeWidth={2} />
            <Circle cx={10} cy={10} r={3} fill={green} />
            <Line
              x1={16}
              y1={16}
              x2={22}
              y2={22}
              stroke={ink}
              strokeWidth={2}
            />
             </Svg>
          <Text
            style={{
              marginLeft: 7,
              fontSize: 14,
              fontFamily: "ReportSans-Bold",
              flexGrow: 1,
            }}
          >
            CareerLens <Text style={{ color: green }}>AI</Text>
          </Text>
          <Text style={cap}>RESUME ANALYSIS</Text>
        </View>
        <Text
          style={{
            fontFamily: "ReportSans-Bold",
            fontSize: 30,
            letterSpacing: -1,
            marginTop: 20,
          }}
        >
          {d.role}
        </Text>
        <Text style={{ fontSize: 10, color: muted, marginTop: 5 }}>
          Analyzed {d.analyzed} / Exported {d.exported}
        </Text>
        <View
          wrap={false}
          style={{
            ...row,
            marginTop: 19,
            padding: 19,
            backgroundColor: ink,
            borderRadius: 8,
            color: "white",
          }}
        >
          <View style={{ width: 181 }}>
            <Text style={{ ...cap, color: "#9EE5CA" }}>ESTIMATED MATCH</Text>
            <Text
              style={{
                fontFamily: "ReportSans-Bold",
                fontSize: d.score == null ? 22 : 41,
                marginTop: 8,
                letterSpacing: -1,
              }}
            >
                {pct(d.score)}
            </Text>
          </View>
          <View
            style={{
              flexGrow: 1,
              borderLeftWidth: 1,
              borderLeftColor: "#45645E",
              paddingLeft: 20,
            }}
             >
            {[d.required, d.preferred].map((s, i) => (
              <View key={i} style={{ marginTop: i ? 15 : 0 }}>
                <View style={row}>
                  <Text style={{ flexGrow: 1 }}>
                    {i ? "Preferred" : "Required"} skills
                  </Text>
                  <Text style={{ fontFamily: "ReportSans-Bold" }}>
                    {pct(s.coverage)}
                  </Text>
                </View>
                {s.coverage != null && (
                    <View
                    style={{
                      height: 4,
                      marginTop: 6,
                      backgroundColor: "#44655F",
                    }}
                  >
                    <View
                      style={{
                        height: 4,
                        width: (s.coverage + "%") as `${number}%`,
                        backgroundColor: "#8FE2C2",
                      }}
                      />
                  </View>
                )}
              </View>
            ))}
          </View>
        </View>
        <Text
          minPresenceAhead={64}
          style={{ fontFamily: "ReportSans-Bold", fontSize: 17, marginTop: 23 }}
        >
          Skills in the job description
        </Text>
        <View style={{ ...row, ...border, paddingVertical: 12 }}>
          {["CATEGORY", "FOUND IN RESUME", "NOT DETECTED"].map((v, i) => (
            <Text key={v} style={{ ...cap, width: [105, 253, 157][i] }}>
              {v}
            </Text>
          ))}
        </View>
        {[d.required, d.preferred].map((s, i) => (
          <View
            key={i}
            style={{
              ...row,
              ...border,
              alignItems: "flex-start",
              paddingVertical: 12,
              lineHeight: 1.15,
            }}
             >
            <View style={{ width: 105 }}>
              <Text style={{ fontFamily: "ReportSans-Bold" }}>
                {i ? "Preferred" : "Required"}
              </Text>
              <Text style={{ color: muted, fontSize: 9.5 }}>
                {s.matched.length + s.undetected.length
                  ? s.matched.length +
                    " of " +
                    (s.matched.length + s.undetected.length) +
                    " found"
                  : "No skills listed"}
              </Text>
            </View>
             <Text style={{ width: 253, paddingRight: 18 }}>
              {s.matched.join(", ") || "—"}
            </Text>
            <Text style={{ width: 157, fontFamily: "ReportSans-Bold" }}>
              {s.undetected.join(", ") || "—"}
            </Text>
          </View>
        ))}
        {d.advice && (
          <View
            wrap={false}
            style={{
              marginTop: 18,
              padding: 15,
              borderLeftWidth: 3,
              borderLeftColor: green,
              backgroundColor: "#EDF7F3",
            }}
             >
            <Text style={cap}>WHAT TO REVIEW FIRST</Text>
            <Text style={{ fontSize: 11, lineHeight: 1.45, marginTop: 6 }}>
              {d.advice}
            </Text>
          </View>
        )}
        <Text
          minPresenceAhead={80}
          style={{ fontSize: 17, fontFamily: "ReportSans-Bold", marginTop: 16 }}
        >
             How the score adds up
        </Text>
        {[
          ["Factor", "Weight", "Input", "Points"],
          ...d.factors.map((f) => [
            f.name,
            pct(f.weightPercent),
            pct(f.inputPercent),
            f.points?.toFixed(2) ?? "—",
          ]),
        ].map((cells, i) => (
          <View
            wrap={false}
            key={i}
            style={{ ...row, ...border, paddingVertical: 7 }}
          >
             {cells.map((c, j) => (
              <Text
                key={j}
                style={{
                  width: [245, 90, 90, 90][j],
                  textAlign: j ? "right" : "left",
                  fontSize: i ? 10.5 : 9.5,
                  fontFamily: !i || j === 3 ? "ReportSans-Bold" : "ReportSans",
                  color: i ? ink : muted,
                }}
              >
                {c}
              </Text>
            ))}
          </View>
        ))}
        <Text
          style={{
            marginTop: 10,
            fontSize: 9.5,
            color: muted,
            lineHeight: 1.45,
          }}
        >
          Scoring {d.version}.{" "}
          {d.cosine != null
            ? "Text similarity compares the meaning of the resume and job description. The raw cosine score was " +
              d.cosine.toFixed(3) +
              " on a scale from -1 to 1. "
            : ""}
          Displayed values are rounded.
        </Text>
        <View
          fixed
          style={{
            position: "absolute",
            bottom: 26,
            left: 40,
            right: 40,
            borderTopWidth: 0.7,
            borderTopColor: line,
            paddingTop: 10,
            ...row,
          }}
           >
          <Text style={{ color: muted, fontSize: 8.8, flexGrow: 1 }}>
            The score estimates job alignment. It is not an official ATS score
            or a hiring probability.
          </Text>
          <Text
            style={cap}
            render={({ pageNumber, totalPages }) =>
              pageNumber + " / " + totalPages
            }
          />
        </View>
      </Page>
  );
}
