import pytest


def pytest_configure(config):
    config.option.basetemp = r"D:\Projects\okul\graduation_project_data\temp\pytest_tmp"
