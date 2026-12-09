class Debim < Formula
  include Language::Python::Virtualenv

  desc "Minimal Git-native Declarative BIM engine & MCP Server for AI agents and humans"
  homepage "https://github.com/PRIDA-TAKON/debim"
  url "https://github.com/PRIDA-TAKON/debim/archive/refs/tags/v2.2.3.tar.gz"
  sha256 "a275c7e00663e3edcc42f6f3eadab1fb8f974f01ef1fb0841a0abc1329ff1788"
  license "MIT"

  depends_on "python@3.11"

  def install
    venv = virtualenv_create(libexec, "python3.11")
    venv.pip_install "debim[all]==#{version}"
    bin.install_symlink libexec/"bin/debim"
    bin.install_symlink libexec/"bin/bim"
  end

  test do
    assert_match "debim version", shell_output("#{bin}/debim --version")
  end
end
