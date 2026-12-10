import { useEffect, useRef, useState } from "react";
import { Download } from "lucide-react";
import { jsPDF } from "jspdf";
import { QRCodeCanvas } from "qrcode.react";
import { Button, Modal, useToast } from "../../../design/components";
import { getParticipationQrCodeCampagne } from "../../campagnes";
import { getParticipationQrCode } from "../api";

export default function QrCodeModal({ open, onClose, participationId, type = "evenement" }) {
  const toast = useToast();
  const canvasWrapRef = useRef(null);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !participationId) return;
    let alive = true;
    setLoading(true);
    setData(null);
    const fetchQr = type === "campagne" ? getParticipationQrCodeCampagne : getParticipationQrCode;
    fetchQr(participationId)
      .then((res) => { if (alive) setData(res); })
      .catch((err) => { if (alive) toast(err.message || "Impossible de charger le QR code."); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [open, participationId, type]);

  const getDataUrl = () => canvasWrapRef.current?.querySelector("canvas")?.toDataURL("image/png") || "";

  const copyCode = async () => {
    if (!data?.code_qr) return;
    try { await navigator.clipboard.writeText(String(data.code_qr)); toast("Code copié."); }
    catch { toast("Impossible de copier le code."); }
  };

  const download = () => {
    const url = getDataUrl();
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = `qr-${type}-${participationId}.png`;
    a.click();
  };

  const downloadBadge = () => {
    const qr = getDataUrl();
    if (!qr || !data) {
      toast("Le badge PDF n’est pas encore prêt.");
      return;
    }

    try {
      const pdf = new jsPDF({ orientation: "portrait", unit: "mm", format: "a5" });
      const pageWidth = pdf.internal.pageSize.getWidth();
      const title = data.campagne || data.evenement || "Participation";
      const periode = type === "campagne"
        ? [data.date_debut, data.date_fin].filter(Boolean).map((date) => new Date(date).toLocaleDateString("fr-TN")).join(" → ")
        : data.date_evenement ? new Date(data.date_evenement).toLocaleString("fr-TN") : "—";
      const slug = title.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase();

      pdf.setFillColor(250, 248, 241);
      pdf.rect(0, 0, pageWidth, 210, "F");
      pdf.setDrawColor(31, 58, 107);
      pdf.setLineWidth(0.7);
      pdf.roundedRect(8, 8, pageWidth - 16, 194, 5, 5, "S");
      pdf.setFillColor(31, 58, 107);
      pdf.roundedRect(8, 8, pageWidth - 16, 32, 5, 5, "F");
      pdf.rect(8, 31, pageWidth - 16, 9, "F");
      pdf.setTextColor(255, 255, 255);
      pdf.setFont("helvetica", "bold");
      pdf.setFontSize(10);
      pdf.text("MOUBEDRA · BADGE DE PARTICIPATION", 15, 20);
      pdf.setFont("helvetica", "normal");
      pdf.setFontSize(9);
      pdf.text(type === "campagne" ? "Campagne solidaire" : "Événement solidaire", 15, 30);

      pdf.setTextColor(31, 45, 68);
      pdf.setFont("helvetica", "bold");
      pdf.setFontSize(16);
      const titleLines = pdf.splitTextToSize(title, pageWidth - 30);
      let y = 50;
      pdf.text(titleLines, 15, y);
      y += titleLines.length * 7 + 7;

      const addField = (label, value) => {
        pdf.setTextColor(105, 117, 134);
        pdf.setFont("helvetica", "bold");
        pdf.setFontSize(8);
        pdf.text(label.toUpperCase(), 15, y);
        const lines = pdf.splitTextToSize(String(value || "—"), pageWidth - 30);
        pdf.setTextColor(31, 45, 68);
        pdf.setFont("helvetica", "normal");
        pdf.setFontSize(11);
        pdf.text(lines, 15, y + 6);
        y += 6 + lines.length * 5 + 5;
      };

      addField("Période", periode);
      addField("Lieu", data.lieu);
      addField("Participant", data.participant);

      const qrSize = 42;
      const qrY = Math.min(Math.max(y, 132), 147);
      pdf.addImage(qr, "PNG", (pageWidth - qrSize) / 2, qrY, qrSize, qrSize);
      pdf.setFont("helvetica", "bold");
      pdf.setFontSize(8);
      pdf.setTextColor(105, 117, 134);
      pdf.text("CODE DE POINTAGE", pageWidth / 2, qrY + qrSize + 7, { align: "center" });
      pdf.setFont("helvetica", "normal");
      pdf.setFontSize(8);
      pdf.setTextColor(31, 45, 68);
      pdf.text(String(data.code_qr), pageWidth / 2, qrY + qrSize + 12, { align: "center" });
      pdf.save(`badge-${slug || "participation"}.pdf`);
    } catch (error) {
      toast(error.message || "Impossible de générer le badge PDF.");
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="QR code de participation" width={520}
      actions={<><Button variant="ghost" onClick={copyCode} disabled={!data}>Copier</Button><Button variant="ghost" icon={Download} onClick={download} disabled={!data}>QR PNG</Button><Button icon={Download} onClick={downloadBadge} disabled={!data}>Badge PDF</Button></>}>
      {loading && <p>Chargement du QR code…</p>}
      {data && (
        <div style={{ display: "grid", gap: 12, justifyItems: "center" }}>
          <div ref={canvasWrapRef} style={{ background: "#fff", padding: 12, borderRadius: 12 }}>
            <QRCodeCanvas value={String(data.code_qr)} size={220} includeMargin />
          </div>
          <div style={{ width: "100%", fontSize: 14 }}>
            <p><strong>{type === "campagne" ? "Campagne" : "Événement"} :</strong> {data.campagne || data.evenement}</p>
            <p><strong>Période :</strong> {type === "campagne"
              ? [data.date_debut, data.date_fin].filter(Boolean).join(" → ")
              : data.date_evenement ? new Date(data.date_evenement).toLocaleString("fr-TN") : "—"}</p>
            <p><strong>Lieu :</strong> {data.lieu || "—"}</p>
            <p><strong>Participant :</strong> {data.participant || "?"}</p>
            <p style={{ wordBreak: "break-all" }}><strong>Code :</strong> {String(data.code_qr)}</p>
          </div>
        </div>
      )}
    </Modal>
  );
}
