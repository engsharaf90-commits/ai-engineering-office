"use client";
import Link from "next/link";
import { useI18n } from "@/lib/i18n";
import { Card } from "@/components/ui";
import { DepartmentPage } from "@/components/department";

export default function EngineeringPage() {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  return (
    <DepartmentPage
      title={t("engineering")}
      subtitle={ar ? "المكتب الفني: 10 مهندسين يرفعون تقاريرهم لمدير المكتب الفني. الحسابات تتطلب مصادر موثقة، والحسابات الحرجة للسلامة لا تُصدر إلا بموافقتك." : "Technical office: 10 engineers reporting to the Technical Office Manager. Calculations require cited sources; safety-critical results are released only with your approval."}
      departments={["technical"]}
      workflow="engineering_workflow"
      withProject
    >
      <Card title={ar ? "قواعد الجودة الهندسية" : "Engineering quality rules"}>
        <ul className="list-disc space-y-1 ps-5 text-sm">
          <li>{ar ? "لا يخترع أي موظف أكواداً أو كميات أو أسعاراً — كل رقم يجب أن يكون له مصدر." : "No agent invents codes, quantities or prices — every figure must have a source."}</li>
          <li>{ar ? "ارفع الأكواد والمعايير المرخصة في قاعدة المعرفة (فئة standards) ليستشهد بها الموظفون." : "Upload the codes and standards you are licensed to use to the Knowledge Base (category: standards) so agents can cite them."}</li>
          <li>{ar ? "كل مُخرج يمر بمراجعة داخلية، ثم موافقتك قبل إرساله للعميل." : "Every deliverable goes through internal review, then your approval before it reaches a client."}</li>
        </ul>
        <Link href="/knowledge" className="mt-2 inline-block text-sm text-primary">{t("knowledge")} →</Link>
      </Card>
    </DepartmentPage>
  );
}
