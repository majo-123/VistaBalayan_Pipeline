"""Human-readable, evidence-bound console output for VistaBalayan ETL runs."""
from __future__ import annotations

import io
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

from pipeline.load import TABLES


def _section(title: str) -> list[str]:
    return ["=" * 64, title, "=" * 64]


def _status(value: object) -> str:
    return str(value) if value is not None else "NOT REPORTED"


def read_back_target(target: Path, batch_id: str, load_result: dict) -> dict:
    """Verify the approved batch in the actual local SQLite target without writing."""
    try:
        uri = "file:" + quote(str(target.resolve()).replace("\\", "/"), safe="/:" ) + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            rows = {name: int(conn.execute(f'SELECT COUNT(*) FROM "{name}" WHERE batch_id = ?', (batch_id,)).fetchone()[0])
                    for name, _, _, _ in TABLES}
            log = conn.execute('SELECT status, records_received FROM load_log WHERE batch_id = ?', (batch_id,)).fetchone()
        expected = {entry['table']: entry['records_received'] for entry in load_result.get('tables', [])}
        ok = bool(log and log[0] == 'SUCCESS' and log[1] == load_result.get('records_received')
                  and all(rows.get(table) == received for table, received in expected.items())
                  and len(expected) == len(TABLES))
        return {'status': 'PASS' if ok else 'FAIL', 'tables': rows, 'audit_status': log[0] if log else 'MISSING',
                'audit_received': log[1] if log else None}
    except (OSError, sqlite3.Error, ValueError) as exc:
        return {'status': 'FAIL', 'tables': {}, 'error_type': type(exc).__name__}


def render_pipeline_result(result: dict, source_mode: str, target: Path, readback: dict | None = None) -> str:
    """Summarize actual returned fields. Never print source rows or unstructured logs."""
    lines = _section('VistaBalayan ETL: EXTRACTION -> STAGING -> TRANSFORMATION -> LOADING')
    lines += [f'Source mode: {source_mode}', f'Local reporting target: {target}',
              'This is a completed-run summary, not a live progress log.', '']
    extraction = result.get('extraction')
    if extraction:
        lines += _section('EXTRACTION — SOURCE CSV AND APPROVAL')
        lines += [f"Run ID: {_status(extraction.get('pipeline_run_id'))}",
                  f"Status: {_status(extraction.get('overall_status'))} | Decision: {_status(extraction.get('acceptance_decision'))}"]
        for table, meta in extraction.get('tables', {}).items():
            lines.append(f"  {table}: read={_status(meta.get('records_read'))}, saved={_status(meta.get('records_extracted'))}, "
                         f"rejected={_status(meta.get('records_rejected'))}, status={_status(meta.get('status'))}")
            for key in ('blank_primary_key_count', 'duplicate_primary_key_count', 'invalid_uuid_count'):
                if key in meta:
                    lines.append(f'    {key}={meta[key]}')
            missing = meta.get('missing_required_values') or {}
            if 'missing_required_values' in meta:
                lines.append('    missing required by field: ' +
                             (', '.join(f'{name}={count}' for name, count in sorted(missing.items())) or 'none'))
            for issue in meta.get('validation_issues') or []:
                lines.append(f"    check: {_status(issue.get('check'))} [{_status(issue.get('severity'))}]")
        contract = extraction.get('source_contract')
        if contract:
            lines.append(f"Source schema contract: {_status(contract.get('status'))}")
    else:
        lines.append('EXTRACTION: NOT RUN')

    staging = result.get('sqlite')
    if staging:
        lines += _section('STAGING — SQLITE HANDOVER')
        lines += [f"Status: {_status(staging.get('overall_status'))} | Decision: {_status(staging.get('acceptance_decision'))}",
                  f"Parent extraction: {_status(staging.get('pipeline_run_id'))}",
                  f"Handover: {Path(staging['handover_path']).name if staging.get('handover_path') else 'NOT REPORTED'}"]
        for table, meta in staging.get('tables', {}).items():
            lines.append(f"  {table}: staged={_status(meta.get('records_read'))}, validation={_status(meta.get('validation_result'))}")
    else:
        lines.append('STAGING: NOT RUN')

    validation = result.get('validation')
    if validation:
        lines += _section('STAGING VALIDATION')
        lines.append(f"Status: {_status(validation.get('overall_status'))}")
        for check in validation.get('checks', []):
            column = f" ({check['column']})" if check.get('column') else ''
            lines.append(f"  {_status(check.get('table', 'global'))}.{_status(check.get('check'))}{column}: {_status(check.get('severity'))}")
    else:
        lines.append('STAGING VALIDATION: NOT RUN')

    transformation = result.get('transformation')
    if transformation:
        lines += _section('TRANSFORMATION — QUALITY AND APPROVAL')
        lines += [f"Run ID: {_status(transformation.get('run_id'))} | Parent: {_status(transformation.get('parent_run_id'))}",
                  f"Batch ID: {_status(transformation.get('batch_id'))}",
                  f"Status: {_status(transformation.get('overall_status'))} | Decision: {_status(transformation.get('acceptance_decision'))}"]
        for table, meta in transformation.get('datasets', {}).items():
            lines.append(f"  {table}: records_read={_status(meta.get('records_read'))}, "
                         f"records_output={_status(meta.get('records_output'))}, records_rejected={_status(meta.get('records_rejected'))}")
        lines.append(f"Quarantined rows: {_status(transformation.get('quarantine_count'))}")
        v = transformation.get('validation') or {}
        lines.append(f"rejection_rate_percent={_status(v.get('rejection_rate_percent'))}")
        checks = v.get('checks') or {}
        for name, status in sorted(checks.items()):
            if status != 'PASS':
                lines.append(f'  quality check {name}: {status}')
        lines.append(f"Quality checks: {sum(value == 'PASS' for value in checks.values())} passed, "
                     f"{sum(value != 'PASS' for value in checks.values())} non-pass")
        for name, count in transformation.get('business_outputs', {}).items():
            lines.append(f'  derived CSV {name}: {count} rows (not a SQL table)')
        if transformation.get('handover_manifest'):
            lines.append(f"Handover manifest: {Path(transformation['handover_manifest']).name}")
    else:
        lines.append('TRANSFORMATION: NOT RUN')

    loaded = result.get('load')
    if loaded:
        lines += _section('LOADING — LOCAL REPORTING SQLITE')
        lines += [f"Status: {_status(loaded.get('status'))} | Decision: {_status(loaded.get('acceptance_decision'))}",
                  f"pre-load={_status(loaded.get('pre_load_result'))} | post-load={_status(loaded.get('post_load_result'))}",
                  f"received={_status(loaded.get('records_received'))}, inserted={_status(loaded.get('records_inserted'))}, "
                  f"updated={_status(loaded.get('records_updated'))}, rejected={_status(loaded.get('records_rejected'))}"]
        for entry in loaded.get('tables', []):
            lines.append(f"  {entry['table']}: received={entry['records_received']}, inserted={entry['records_inserted']}, updated={entry['records_updated']}")
        for error in loaded.get('errors', []):
            lines.append(f"  load error code: {_status(error.get('error_code'))}")
        if readback is not None:
            lines.append(f"Target read-back: {readback['status']} | audit={_status(readback.get('audit_status'))} "
                         f"| audit_received={_status(readback.get('audit_received'))}")
            for table, count in readback.get('tables', {}).items():
                lines.append(f'  verified batch {table}: {count} rows')
            if readback.get('error_type'):
                lines.append(f"  read-back error type: {readback['error_type']}")
    else:
        lines.append('LOADING: NOT RUN')

    lines += _section(f"FINAL ETL STATUS: {_status(result.get('overall_status'))}")
    if result.get('stage') != 'complete':
        lines.append(f"Stopped at stage: {_status(result.get('stage'))}; downstream stages were not run.")
    return '\n'.join(lines)


def run_member_tests(test_dir: Path) -> dict:
    """Discover and execute the actual three member classes, without an ETL run."""
    loader = unittest.TestLoader()
    suite = loader.discover(str(test_dir), pattern='test_sqa_19_cases.py', top_level_dir=str(test_dir))
    def flatten(container):
        for item in container:
            if isinstance(item, unittest.TestSuite):
                yield from flatten(item)
            else:
                yield item
    discovered = list(flatten(suite))
    groups, all_cases = [], []
    for member in (1, 2, 3):
        name = f'Member{member}Cases'
        cases = [case for case in discovered if case.__class__.__name__ == name]
        runner = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0)
        outcome = runner.run(unittest.TestSuite(cases))
        failed_ids = {case.id().split(' (', 1)[0] for case, _ in outcome.failures}
        error_ids = {case.id().split(' (', 1)[0] for case, _ in outcome.errors}
        skipped_ids = {case.id() for case, _ in outcome.skipped}
        for case in cases:
            status = ('ERROR' if case.id() in error_ids else 'FAILED' if case.id() in failed_ids
                      else 'SKIPPED' if case.id() in skipped_ids else 'PASSED')
            all_cases.append({'member': member, 'name': case._testMethodName, 'status': status})
        groups.append({'member': member, 'run': outcome.testsRun, 'passed': sum(c['status'] == 'PASSED' for c in all_cases if c['member'] == member),
                       'failed': len(outcome.failures), 'errors': len(outcome.errors), 'skipped': len(outcome.skipped),
                       'success': outcome.wasSuccessful() and bool(cases)})
    return {'groups': groups, 'cases': all_cases, 'success': all(g['success'] for g in groups)}


def render_member_tests(report: dict) -> str:
    lines = _section('VISTABALAYAN SQA — UNIT TEST VERIFICATION')
    lines.append('Separate from ETL execution; tests use mocks, fixtures and temporary SQLite.')
    for group in report['groups']:
        member = group['member']
        lines += _section(f"MEMBER {member}: {group['run']} DISCOVERED CASES")
        for case in report['cases']:
            if case['member'] == member:
                lines.append(f"  [{case['status']}] {case['name']}")
        lines.append(f"Result: {'PASSED' if group['success'] else 'FAILED'} | Passed: {group['passed']} | "
                     f"Failed: {group['failed']} | Errors: {group['errors']} | Skipped: {group['skipped']}")
    lines += _section(f"FINAL UNIT TEST STATUS: {'PASS' if report['success'] else 'FAIL'}")
    lines.append(f"Groups passed: {sum(g['success'] for g in report['groups'])}/{len(report['groups'])}")
    lines.append(f"Cases passed: {sum(g['passed'] for g in report['groups'])}/{sum(g['run'] for g in report['groups'])}")
    return '\n'.join(lines)
