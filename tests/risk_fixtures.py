from risk_assessment import VERSION


def risk_answers(level=3):
    choices = [0]*20
    choices[14] = 1
    choices[16] = 2
    choices[19] = 3
    if level == 2:
        choices[3] = 1
        choices[4] = 1
    if level >= 3:
        choices = [3]*20
        choices[16] = 1
    return {'version': VERSION, 'choices': choices, 'capacity': True, 'truthful': True}
