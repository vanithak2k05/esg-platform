import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get } from '../api'
import { Page, Stat, Table, usePoll } from '../ui'
export default function Accuracy() {
  const [ev] = usePoll(() => get('/eval/latest'), 0)
  if (!ev) return <Page title="Accuracy" sub="No evaluation results found."><div className="card text-sm">Run <code>python eval/run_eval.py</code> to measure accuracy on the labelled ground-truth set. Scores are never shown unless they were measured.</div></Page>
  const cats = Object.keys(ev.autofill.dev_questionnaires_A_B.by_category).map((k) => ({ cat: k.replaceAll('_', ' '), dev: ev.autofill.dev_questionnaires_A_B.by_category[k].accuracy, holdout: ev.autofill.holdout3_questionnaire_E?.by_category?.[k]?.accuracy ?? 0 }))
  return (
    <Page title="Accuracy" sub={`Measured ${ev.generated_utc || ev.at}. ${ev.dataset}`}>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4"><Stat label="Extraction F1" value={ev.extraction.f1} hint={`P ${ev.extraction.precision} · R ${ev.extraction.recall} · ${ev.extraction.labelled_metrics} labelled`} />
        <Stat label="Auto-fill accuracy" value={ev.autofill.accuracy} hint={`dev ${ev.autofill.dev_questionnaires_A_B.accuracy} · clean hold-out E ${ev.autofill.holdout3_questionnaire_E?.accuracy} (C ${ev.autofill.holdout_questionnaire_C.accuracy}, D ${ev.autofill.holdout2_questionnaire_D?.accuracy} contaminated)`} />
        <Stat label="Evidence coverage" value={ev.evidence.coverage} hint={`retrieval accuracy ${ev.evidence.retrieval_accuracy}`} /><Stat label="Validation pass rate" value={ev.validation.pass_rate} hint={`${ev.validation.passed}/${ev.validation.total}`} /></div>
      <div className="card"><h3 className="font-semibold mb-2">Auto-fill accuracy by category: development vs clean hold-out E (written after fixes)</h3><ResponsiveContainer width="100%" height={260}><BarChart data={cats}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="cat" /><YAxis domain={[0, 1]} /><Tooltip /><Legend /><Bar dataKey="dev" fill="#2f8f5b" /><Bar dataKey="holdout" fill="#c28b2c" /></BarChart></ResponsiveContainer>
        <p className="text-xs text-slate-500 mt-2">Development questionnaires (A, B) were used while building the mapper, so they overstate real-world accuracy. The hold-out (C) paraphrases were written before the mapper existed and never used for tuning.</p></div>
      <div className="grid md:grid-cols-2 gap-4"><div className="card"><h3 className="font-semibold mb-2">OCR</h3>{Object.entries(ev.ocr).map(([f, o]) => <p key={f} className="text-sm">{f}: char similarity {o.char_similarity} · word recall {o.word_recall} · tesseract confidence {o.tesseract_mean_confidence}</p>)}</div>
        {ev.stress_test && <div className="card"><h3 className="font-semibold mb-2">Stress test</h3><p className="text-sm">{ev.stress_test.questions} questions end-to-end in {ev.stress_test.total_seconds}s ({ev.stress_test.questions_per_second} q/s) · auto-fill accuracy {ev.stress_test.autofill_accuracy}</p></div>}</div>
      <div className="card"><h3 className="font-semibold mb-2">Remaining errors ({ev.autofill.errors.length})</h3><Table rows={ev.autofill.errors} cols={[{ k: 'qid', h: 'Item' }, { k: 'question', h: 'Question' }, { k: 'status', h: 'Got' }, { k: 'answer', h: 'Answer' }]} empty="None" /></div>
    </Page>)
}
