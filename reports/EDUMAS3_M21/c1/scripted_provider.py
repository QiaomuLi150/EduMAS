"""Numerically consistent scripted provider for exercising M1 v2 without gold."""
import argparse
import json
from pathlib import Path
import sys

import httpx
import uvicorn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.root / 'scripts'))
    from m15c1_mock_provider import app, W

    async def solve(request):
        system = json.loads(request.content)['messages'][0]['content']
        if 'Domain Solver' in system:
            artifact = {'steps': ['Subtract 6, then divide by 3.'],
                        'numeric_value': 14, 'units': None, 'final_answer': 'x = 14',
                        'checkable_expression': '(48-6)/3'}
        elif 'single expert STEM tutor' in system:
            artifact = {'steps': ['Subtract 6, then divide by 3.'], 'checkable_expression': '(48-6)/3', 'numeric_value': 14, 'units': None, 'final_answer': 'x = 14', 'diagnosis': None, 'response_text': 'x = 14'}
        elif 'Teaching agent' in system:
            artifact = {'mode': 'explanation', 'text': 'Subtract 6, then divide by 3. x = 14.', 'concept_refs': []}
        elif 'Verifier' in system:
            artifact = {'status': 'pass', 'independent_answer': 'x = 14',
                        'issue_codes': [], 'implicated_roles': [], 'notes': 'The arithmetic is correct.'}
        else:
            artifact = {'evidence': [], 'misconception': '', 'predicted_error': '', 'uncertainty': 'low'}
        payload = {'action': 'complete', 'artifact': artifact}
        return httpx.Response(200, json={'id': 'scripted', 'choices': [
            {'message': {'content': json.dumps(payload)}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 40, 'completion_tokens': 10, 'total_tokens': 50}})

    W.base = solve
    uvicorn.run(app, host='127.0.0.1', port=args.port, log_level='error')


if __name__ == '__main__':
    main()
